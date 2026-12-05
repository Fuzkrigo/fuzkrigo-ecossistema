"""Junção das faixas e o Integrador (R14).
Joining the lanes and the Integrator (R14).

Sem conflito, segue. Com conflito, o Integrador resolve só os arquivos da lista e a junção é
tentada de novo. Se ainda houver conflito depois dele, o usuário decide.
With no conflict, it goes on. With a conflict, the Integrator solves only the listed files and
the join is tried again. If a conflict remains after it, the user decides.
"""
TITULO_DO_CONFLITO = "Conflito na junção"
FASE_DO_INTEGRADOR = "integrando"


class Juncao:
    def __init__(self, amb, janelas, avancar):
        self.amb = amb
        self.janelas = janelas
        self.avancar = avancar

    def executar(self):
        amb, d = self.amb, self.amb.d
        conflitos = amb.git.juntar()
        amb.evento("juncao", conflitos=len(conflitos))
        if not conflitos:
            self.avancar()
        elif d["fase"] != FASE_DO_INTEGRADOR:
            d["fase"] = FASE_DO_INTEGRADOR
            self._chamar(conflitos)
        else:
            self._perguntar(conflitos)

    def _chamar(self, conflitos):
        amb = self.amb
        agente = amb.nos["integracao"].agentes[0]
        self.janelas.preparar_rodada(
            agente, agente, "integracao", None, amb.worktree_da_issue, None, "conflito",
            conflitos=conflitos,
        )

    def _perguntar(self, conflitos):
        amb = self.amb
        opcoes = {"integrador": "Chamar o Integrador de novo", "parar": "Parar a issue aqui"}
        linhas = [f"Depois do Integrador, {len(conflitos)} arquivo(s) continuam em conflito."]
        if amb.perguntar(TITULO_DO_CONFLITO, linhas, opcoes) == "parar":
            amb.parar("conflito na junção")
        else:
            self._chamar(conflitos)
