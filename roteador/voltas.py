"""Voltas: devolver tarefas ao executor e vigiar o limite (R3, R6, R7, R10, R17).
Give-backs: returning tasks to the executor and watching the limit (R3, R6, R7, R10, R17).

Uma volta tem dois caminhos. A reprovação do QA, do Code Reviewer ou da Segurança leva a
faixa de volta ao snapshot combinado e recomeça pelo executor. O problema de faixa (arquivo
fora da lista) é corrigido no mesmo lugar, por mensagem. Nos dois, a tarefa ganha uma volta, e
a quarta chama o usuário. Uma tarefa reprovada em rodadas de revisão seguidas abre antes a
consulta ao Orquestrador (R10), que não conta volta. O Gate falho também devolve tarefas (R17).
A give-back has two paths. A rejection by the QA, Code Reviewer or Security sends the lane
back to the combined snapshot and restarts at the executor. A lane problem (a file outside the
list) is fixed in place, by message. In both, the task gains a give-back, and the fourth calls
the user. A task rejected in consecutive review rounds first opens the consultation with the
Orchestrator (R10), which does not count a give-back. A failed Gate also gives tasks back (R17).
"""
from pathlib import Path

from roteador import escrita, mensagens

TITULO_DAS_VOLTAS = "Voltas esgotadas"


class Voltas:
    def __init__(self, amb, janelas):
        self.amb = amb
        self.janelas = janelas

    def autorizar(self, tarefas):
        """Confere o limite de cada tarefa; pergunta quando a volta seria a de fora do limite.
        Checks each task's limit; asks when the give-back would exceed it."""
        d, amb = self.amb.d, self.amb
        for tarefa in tarefas:
            proxima = d["voltas"].get(tarefa, 0) + 1
            limite = amb.grafo.limites.voltas_por_tarefa + d["limites_extra"].get(tarefa, 0)
            if proxima <= limite:
                continue
            opcoes = {
                "mais_uma_volta": f"Mais uma volta para {tarefa} (o limite dela sobe em 1)",
                "parar": "Parar a issue aqui",
            }
            linhas = [f"A tarefa {tarefa} já voltou {d['voltas'].get(tarefa, 0)} vezes (limite {limite})."]
            resposta = amb.interface.perguntar(TITULO_DAS_VOLTAS, linhas, opcoes)
            amb.evento("pergunta", titulo=TITULO_DAS_VOLTAS, resposta=resposta, tarefa=tarefa)
            if resposta == "parar":
                amb.parar(f"voltas esgotadas em {tarefa}")
                return False
            d["limites_extra"][tarefa] = d["limites_extra"].get(tarefa, 0) + 1
            amb.salvar()
        return True

    def contar(self, tarefa, origem):
        d = self.amb.d
        d["voltas"][tarefa] = d["voltas"].get(tarefa, 0) + 1
        self.amb.evento("volta", tarefa=tarefa, volta=d["voltas"][tarefa], origem=origem)

    def _devolver(self, tarefas, origem, relatorio):
        """Autoriza, conta e põe as tarefas na fila das faixas, com o relatório. False se parou.
        Authorizes, counts and queues the tasks on their lanes, with the report. False if stopped."""
        amb, d = self.amb, self.amb.d
        if not self.autorizar(tarefas):
            return False
        por_faixa = {}
        for tarefa in tarefas:
            self.contar(tarefa, origem)
            por_faixa.setdefault(amb.plano.faixa_da_tarefa(tarefa), []).append(tarefa)
        for faixa, ids in por_faixa.items():
            d["faixas"][faixa].update(fila=ids, feitas=[], relatorios={t: [relatorio] for t in ids})
        return True

    def _recomecar(self):
        self.amb.d.update(etapa="executores", fase="inicio", volta_ativa=True)
        self.amb.salvar()

    def _contar_reprovacoes(self, tarefas):
        """As reprovações seguidas: quem não reprovou nesta rodada zera / Consecutive rejections: whoever was not rejected this round resets."""
        d = self.amb.d
        d["reprovacoes"] = {t: d["reprovacoes"].get(t, 0) + 1 for t in tarefas}
        limite = self.amb.grafo.limites.reprovacoes_para_consulta
        return [t for t in tarefas if d["reprovacoes"][t] >= limite]

    def por_reprovacao(self, job, janela, entrega):
        """R6: devolve as tarefas de `devolver_para`; com reprovações seguidas consulta antes (R10).
        R6: gives back the `devolver_para` tasks; with consecutive rejections it consults first (R10)."""
        amb, d = self.amb, self.amb.d
        pedidas = set(entrega["devolver_para"])
        tarefas = [t for t in amb.plano.tarefas if t in pedidas]
        # Caminho absoluto: o relatório está em `.orquestra/` de outra worktree, que o git ignora e
        # os snapshots não levam. Se a faixa consegue lê-lo é decisão do 2d-5 (ai-jail) e do 2d-6.
        # Absolute path: the report lives in another worktree's `.orquestra/`, which git ignores
        # and snapshots do not carry. Whether the lane can read it is for 2d-5 (ai-jail) and 2d-6.
        relatorio = str(Path(janela["worktree"]) / entrega["detalhes"])
        if not self._devolver(tarefas, job["no"], relatorio):
            return False
        d["esperando"].remove(job)
        seguidas = self._contar_reprovacoes(tarefas)
        if seguidas:
            self._abrir_consulta(job["no"], seguidas, relatorio)
        else:
            self._recomecar()
        return True

    def por_gate(self, tarefas, relatorio):
        """R17: o Gate falhou; cada tarefa ganha uma volta e o trabalho recomeça. False se parou.
        R17: the Gate failed; each task gains a give-back and the work restarts. False if stopped."""
        if not self._devolver(tarefas, "gate", relatorio):
            return False
        self._recomecar()
        return True

    # -- consulta (R10, D1) / consultation --

    def _abrir_consulta(self, origem, tarefas, relatorio):
        """O Orquestrador, já aberto, decide se pede o Depurador para cada tarefa, uma de cada vez.
        The Orchestrator, already open, decides whether to request the Debugger for each task, one at a time."""
        d = self.amb.d
        for tarefa in tarefas:
            d["reprovacoes"].pop(tarefa, None)
        d["consulta"] = {
            "origem": origem, "tarefas": list(tarefas), "relatorio": relatorio,
            "fila": list(tarefas), "diagnosticos": {},
        }
        self.amb.evento("consulta", tarefas=list(tarefas), origem=origem)
        self._consultar_proxima()

    def _consultar_proxima(self):
        amb = self.amb
        consulta = amb.d["consulta"]
        agente = amb.nos["consulta"].agentes[0]
        self.janelas.preparar_rodada(
            agente, agente, "consulta", consulta["fila"][0], amb.worktree_da_issue, None,
            "consulta", (consulta["relatorio"],),
        )

    def consulta_entregue(self, job):
        """O Orquestrador concluiu a consulta sem pedir o Depurador / The Orchestrator concluded without requesting the Debugger."""
        self.amb.d["esperando"].remove(job)
        self._proxima_da_consulta()

    def consulta_respondida(self, grupo):
        """O Depurador entregou: o diagnóstico segue com a tarefa / The Debugger delivered: the diagnosis goes with the task."""
        self.amb.d["consulta"]["diagnosticos"][grupo["tarefa"]] = list(grupo["relatorios"])
        self._proxima_da_consulta()

    def _proxima_da_consulta(self):
        amb, d = self.amb, self.amb.d
        consulta = d["consulta"]
        consulta["fila"].pop(0)
        if consulta["fila"]:
            self._consultar_proxima()
            return
        for tarefa, diagnostico in consulta["diagnosticos"].items():
            d["faixas"][amb.plano.faixa_da_tarefa(tarefa)]["relatorios"][tarefa].extend(diagnostico)
        d["consulta"] = None
        self._recomecar()

    def por_faixa(self, job, janela, problemas):
        """R3: o diff da faixa saiu da lista; a tarefa volta ao executor, no mesmo lugar.
        R3: the lane diff left the list; the task goes back to the executor, in place."""
        amb, d = self.amb, self.amb.d
        tarefa = job["tarefa"]
        if not self.autorizar([tarefa]):
            return False
        self.contar(tarefa, "faixa")
        worktree = Path(janela["worktree"])
        relativo = mensagens.arquivo_de_faixa(amb.rodada_do(job))
        escrita.gravar(worktree, relativo, mensagens.relatorio_de_faixa(problemas))
        d["faixas"][janela["faixa"]]["relatorios"][tarefa] = [relativo]
        d["esperando"].remove(job)
        self.janelas.preparar_rodada(
            job["janela"], job["agente"], "executor", tarefa, worktree, janela["faixa"], "volta", (relativo,),
        )
        return True
