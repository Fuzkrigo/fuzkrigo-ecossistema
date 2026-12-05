"""Fechamento das janelas conforme o `grafo.toml` (R15).
Window closing as the `grafo.toml` says (R15).

Os executores fecham quando a etapa de `executores_ao_aprovar` aprova; os agentes de
`fim_da_issue` e o que sobrar, quando a issue acaba; os demais, quando a entrega final do nó é
aceita. Pedido, reprovação e resposta ao usuário nunca fecham o agente: o trabalho dele continua.
Executors close when the `executores_ao_aprovar` step approves; the `fim_da_issue` agents and
whatever is left, when the issue ends; all others, when the node's final delivery is accepted.
A request, a rejection and an answer to the user never close the agent: its work goes on.
"""


class Fechamento:
    def __init__(self, amb, janelas):
        self.amb = amb
        self.janelas = janelas

    def entrega_final(self, job):
        """Fecha a janela do nó que acabou, salvo executor e agente de `fim_da_issue`.
        Closes the finished node's window, except an executor and a `fim_da_issue` agent."""
        if job["no"] != "executor" and job["agente"] not in self.amb.grafo.fim_da_issue:
            self.janelas.fechar(job["janela"])

    def executores(self):
        """Fecha as janelas das faixas / Closes the lane windows."""
        for chave, janela in list(self.amb.d["janelas"].items()):
            if janela["faixa"] is not None:
                self.janelas.fechar(chave)

    def fim_da_issue(self):
        """Fecha tudo o que ainda estiver aberto / Closes everything still open."""
        for chave in list(self.amb.d["janelas"]):
            self.janelas.fechar(chave)
