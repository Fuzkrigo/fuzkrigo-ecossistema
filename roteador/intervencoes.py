"""Quando o agente precisa do usuário: `precisa_de_voce` e `bloqueado` (R11, R12, D2).
When the agent needs the user: `precisa_de_voce` and `bloqueado` (R11, R12, D2).

O roteador mostra o resumo limpo e o caminho dos detalhes; nunca lê o `.md`. A resposta do
usuário vira arquivo, e o mesmo agente ganha uma rodada nova sem contar volta. No bloqueio do
executor há uma terceira saída, "contrato": o Arquiteto ajusta o design, o QA ajusta os testes
de aceite e a tarefa volta ao executor contando uma volta. Um bloqueio por vez passa pelo
Arquiteto e pelo QA; os que chegam enquanto um está em andamento esperam em `fila_de_bloqueios`.
The router shows the cleaned summary and the details path; it never reads the `.md`. The
user's answer becomes a file, and the same agent gets a new round without counting a give-back.
When an executor is blocked there is a third way out, "contrato": the Architect adjusts the
design, the QA adjusts the acceptance tests and the task goes back to the executor, counting
a give-back. One block at a time goes through the Architect and the QA; those arriving while
one is in progress wait in `fila_de_bloqueios`.
"""
from pathlib import Path

TITULO_DA_PRECISA = "O agente precisa de você"
TITULO_DO_BLOQUEIO = "Agente bloqueado"
TITULO_DO_TEXTO = "Escreva a resposta para o agente"
RESPONDER = "Responder ao agente (o texto vira um arquivo para ele ler)"
PARAR = "Parar a issue aqui"


class Intervencoes:
    def __init__(self, amb, janelas, voltas, executores):
        self.amb = amb
        self.janelas = janelas
        self.voltas = voltas
        self.executores = executores

    def _linhas(self, job, janela, entrega):
        alvo = f"{job['no']} {job['tarefa']}" if job["tarefa"] else job["no"]
        detalhes = Path(janela["worktree"]) / entrega["detalhes"]
        return [f"{job['agente']} ({alvo}): {entrega['resumo']}", f"Detalhes: {detalhes}"]

    def _responder(self, job, janela):
        """Pede o texto e dá ao mesmo agente a rodada nova. Texto vazio: a pergunta volta.
        Asks for the text and gives the same agent the new round. Empty text: the question comes back."""
        texto = self.amb.interface.pedir_texto(TITULO_DO_TEXTO)
        if not texto.strip():
            return
        self.amb.d["esperando"].remove(job)
        self.janelas.nova_rodada(job, janela, "resposta", resposta=texto)

    def precisa_de_voce(self, job, janela, entrega):
        """R11 / R11."""
        opcoes = {"responder": RESPONDER, "parar": PARAR}
        resposta = self.amb.perguntar(TITULO_DA_PRECISA, self._linhas(job, janela, entrega), opcoes)
        if resposta == "parar":
            self.amb.parar(f"{job['agente']} precisa de você em {job['no']}")
        else:
            self._responder(job, janela)

    def bloqueado(self, job, janela, entrega):
        """R12, D2. O Integrador não tem tarefa para devolver, então só responde ou para.
        R12, D2. The Integrator has no task to give back, so it only answers or stops."""
        opcoes = {"responder": RESPONDER, "parar": PARAR}
        if job["no"] == "executor":
            opcoes = {"contrato": "Mudar o contrato: o Arquiteto e o QA ajustam e a tarefa volta (conta volta)",
                      **opcoes}
        resposta = self.amb.perguntar(TITULO_DO_BLOQUEIO, self._linhas(job, janela, entrega), opcoes)
        if resposta == "parar":
            self.amb.parar(f"{job['agente']} bloqueado em {job['no']}")
        elif resposta == "responder":
            self._responder(job, janela)
        else:
            self._pelo_contrato(job, janela, entrega)

    # -- o caminho do contrato / the contract path --

    def _pelo_contrato(self, job, janela, entrega):
        amb, d = self.amb, self.amb.d
        if not self.voltas.autorizar([job["tarefa"]]):
            return
        self.voltas.contar(job["tarefa"], "bloqueio")
        relatorio = str(Path(janela["worktree"]) / entrega["detalhes"])
        d["faixas"][janela["faixa"]]["relatorios"][job["tarefa"]] = [relatorio]
        bloqueio = {
            "agente": job["agente"], "no": job["no"], "tarefa": job["tarefa"], "faixa": janela["faixa"],
            "janela": job["janela"], "relatorio": relatorio, "fase": "contrato",
        }
        d["esperando"].remove(job)
        if d["bloqueio"] is None:
            self._iniciar(bloqueio)
        else:
            d["fila_de_bloqueios"].append(bloqueio)
            amb.evento("bloqueio_na_fila", tarefa=job["tarefa"])
            amb.salvar()

    def _iniciar(self, bloqueio):
        self.amb.d["bloqueio"] = bloqueio
        self._chamar("contrato", "contrato", bloqueio["relatorio"])

    def iniciar_da_fila(self):
        """Sem bloqueio em andamento e com fila, começa o próximo; True se começou.
        Com um só salvamento por transição, uma queda entre dois bloqueios deixa "fila cheia e nada
        em andamento", que é exatamente o que este método resolve na retomada.
        With no block in progress and a queue, starts the next; True if it started.
        With a single save per transition, a crash between two blocks leaves "queue full and nothing
        in progress", which is exactly what this method resolves on resumption."""
        d = self.amb.d
        if d["bloqueio"] is not None or not d["fila_de_bloqueios"]:
            return False
        self._iniciar(d["fila_de_bloqueios"].pop(0))
        return True

    def _chamar(self, no, motivo, relatorio):
        agente = self.amb.nos[no].agentes[0]
        self.janelas.preparar_rodada(
            agente, agente, no, None, self.amb.worktree_da_issue, None, motivo, (relatorio,),
        )

    def no_do_contrato(self, job):
        """O job é do Arquiteto ou do QA chamados por um bloqueio? / Is the job the Architect's or QA's, called by a block?"""
        bloqueio = self.amb.d["bloqueio"]
        return bloqueio is not None and job["no"] == bloqueio["fase"]

    def contrato_entregue(self, job):
        """O Arquiteto entregou, e o QA é chamado; o QA entregou, e o executor volta.
        The Architect delivered, and the QA is called; the QA delivered, and the executor returns."""
        d = self.amb.d
        bloqueio = d["bloqueio"]
        d["esperando"].remove(job)
        if bloqueio["fase"] == "contrato":
            bloqueio["fase"] = "testes-aceite"
            self._chamar("testes-aceite", "testes", bloqueio["relatorio"])
            return
        d["bloqueio"] = None
        self.executores.despachar(bloqueio["faixa"])
