"""Pedidos de um agente a outro (R9): o Pesquisador e o Depurador.
Requests from one agent to another (R9): the Researcher and the Debugger.

Uma entrega com `pedidos` é uma rodada intermediária. Cada pedido abre o agente no nó dele, na
worktree de quem pediu e com a pergunta no `detalhes` do pedido. Quando todos entregam, quem
pediu ganha uma rodada nova, sem contar volta, com os relatórios. Quem pede a partir do nó
`consulta` (D1) não ganha rodada: o diagnóstico segue para o executor (R10).
A delivery with `pedidos` is an intermediate round. Each request opens the agent on its node,
in the requester's worktree and with the question in the request's `detalhes`. When all
deliver, the requester gets a new round, without counting a give-back, with the reports. A
requester at the `consulta` node (D1) gets no round: the diagnosis goes to the executor (R10).
"""
from pathlib import Path

TITULO_DOS_PEDIDOS = "Pedidos demais"
# O nó em que cada agente atende um pedido (desenho, regra 5; D1) / The node where each agent serves a request.
NO_DO_PEDIDO = {"pesquisador": "pesquisa", "depurador": "depuracao"}


class Pedidos:
    def __init__(self, amb, janelas):
        self.amb = amb
        self.janelas = janelas

    def _autorizar(self, job):
        """Conta a rodada com pedido; na terceira, pergunta. False se o usuário mandou parar.
        Counts the round with a request; at the third, asks. False if the user said to stop."""
        amb, d = self.amb, self.amb.d
        chave = f"{job['agente']}|{job['tarefa'] or ''}"
        rodadas = d["rodadas_com_pedido"].get(chave, 0) + 1
        if rodadas > amb.grafo.limites.rodadas_com_pedido:
            opcoes = {"atender": "Atender os pedidos mais uma vez", "parar": "Parar a issue aqui"}
            linhas = [f"O agente {job['agente']} pediu ajuda em {rodadas} rodadas ({job['no']})."]
            if amb.perguntar(TITULO_DOS_PEDIDOS, linhas, opcoes) == "parar":
                amb.parar(f"pedidos demais de {job['agente']} em {job['no']}")
                return False
        d["rodadas_com_pedido"][chave] = rodadas
        return True

    def abrir(self, job, janela, entrega):
        """Abre cada pedido; a rodada de quem pediu fica de lado até todos entregarem.
        Opens each request; the requester's round is set aside until all deliver."""
        amb, d = self.amb, self.amb.d
        if not self._autorizar(job):
            return
        grupo = {
            "de": job["janela"], "no": job["no"], "agente": job["agente"], "tarefa": job["tarefa"],
            "rodada": job["rodada"], "destino": "consulta" if job["no"] == "consulta" else "pedinte",
            "pendentes": [], "relatorios": [],
        }
        d["esperando"].remove(job)
        d["pedidos"].append(grupo)
        amb.evento("pedido", agente=job["agente"], no=job["no"], tarefa=job["tarefa"],
                   pedidos=[pedido["agente"] for pedido in entrega["pedidos"]])
        for pedido in entrega["pedidos"]:
            self._abrir_um(grupo, janela, pedido)
        amb.salvar()

    def _abrir_um(self, grupo, janela, pedido):
        no = self.amb.nos[NO_DO_PEDIDO[pedido["agente"]]]
        chave = f"{pedido['agente']}@{grupo['de']}"
        grupo["pendentes"].append(chave)
        worktree = Path(janela["worktree"])
        self.janelas.preparar_rodada(
            chave, pedido["agente"], no.nome, grupo["tarefa"] if no.tarefa else None, worktree,
            None, "pedido", (str(worktree / pedido["detalhes"]),),
        )

    def grupo_de(self, job):
        """O grupo em que `job` é um pedido pendente, ou None / The group where `job` is a pending request, or None."""
        return next((g for g in self.amb.d["pedidos"] if job["janela"] in g["pendentes"]), None)

    def atendido(self, job, janela, grupo, entrega):
        """Um pedido entregou: fecha o agente e, com todos prontos, devolve o grupo (ou None).
        Quem pediu ganha a rodada nova aqui, salvo na consulta.
        A request delivered: closes the agent and, with all done, returns the group (or None).
        The requester gets the new round here, except at the consultation."""
        amb, d = self.amb, self.amb.d
        d["esperando"].remove(job)
        grupo["pendentes"].remove(job["janela"])
        if entrega["detalhes"]:
            grupo["relatorios"].append(str(Path(janela["worktree"]) / entrega["detalhes"]))
        self.janelas.fechar(job["janela"])
        if grupo["pendentes"]:
            amb.salvar()
            return None
        d["pedidos"].remove(grupo)
        if grupo["destino"] == "pedinte":
            pedinte = {"janela": grupo["de"], "agente": grupo["agente"], "no": grupo["no"],
                       "tarefa": grupo["tarefa"]}
            self.janelas.nova_rodada(pedinte, d["janelas"][grupo["de"]], "pedido_atendido", grupo["relatorios"])
        amb.salvar()
        return grupo
