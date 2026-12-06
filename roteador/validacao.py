"""Validação das faixas com o usuário (R13).
Lane validation with the user (R13).
"""
TITULO_DA_VALIDACAO = "Validar as faixas"
TITULO_DO_TEXTO = "Escreva o que o Orquestrador deve ajustar"


class Validacao:
    def __init__(self, amb, janelas, avancar):
        self.amb = amb
        self.janelas = janelas
        self.avancar = avancar

    def _linhas(self):
        plano = self.amb.plano
        return [
            f"{tarefa}: {dados.agente}, faixa {plano.faixa_da_tarefa(tarefa)}, {len(dados.arquivos)} arquivo(s)"
            for tarefa, dados in plano.tarefas.items()
        ]

    def executar(self):
        """Lê o plano e mostra cada tarefa. Aprovar segue; devolver dá uma rodada nova ao Orquestrador.
        Reads the plan and shows each task. Approve goes on; send back gives the Orchestrator a new round."""
        amb, d = self.amb, self.amb.d
        amb.plano = amb.planejador.ler_plano(amb.worktree_da_issue)
        d["plano"] = amb.plano.para_dict()
        amb.evento("plano", tarefas=len(amb.plano.tarefas), faixas=len(amb.plano.faixas))
        amb.salvar()
        opcoes = {
            "aprovar": "Aprovar as faixas", "devolver": "Devolver ao Orquestrador, com o seu texto",
            "parar": "Parar a issue aqui",
        }
        resposta = amb.perguntar(TITULO_DA_VALIDACAO, self._linhas(), opcoes)
        if resposta == "aprovar":
            self.avancar()
        elif resposta == "parar":
            amb.parar("validação das faixas")
        else:
            self._devolver()

    def _devolver(self):
        amb, d = self.amb, self.amb.d
        texto = amb.interface.pedir_texto(TITULO_DO_TEXTO)
        if not texto.strip():
            return
        agente = amb.nos["tarefas"].agentes[0]
        # A etapa volta para `tarefas`: quando ele entregar, a validação roda de novo.
        # The step goes back to `tarefas`: when it delivers, the validation runs again.
        d["etapa"] = "tarefas"
        self.janelas.preparar_rodada(
            agente, agente, "tarefas", None, amb.worktree_da_issue, None, "resposta", resposta=texto,
        )
