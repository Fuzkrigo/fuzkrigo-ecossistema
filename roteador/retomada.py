"""Retomada: o que um `Roteador` novo confere antes de continuar (R20).
Resumption: what a new `Roteador` checks before going on (R20).

Um `Roteador` criado do estado gravado continua de onde o outro parou. Duas coisas pedem o
usuário em vez de repetir às cegas: uma ação iniciada e não confirmada (a abertura, a digitação
ou o commit que a queda interrompeu) e uma janela que morreu sem deixar a entrega.
A `Roteador` created from the recorded state goes on from where the other stopped. Two things
call the user instead of blindly repeating: an action started and not confirmed (the opening,
typing or commit the crash interrupted) and a window that died without leaving the delivery.
"""
import os
from pathlib import Path

from roteador.entrega import caminho_entrega

TITULO_DA_ACAO = "Ação não confirmada"
TITULO_DA_JANELA = "Janela fechada sem entrega"
PARAR = "Parar a issue aqui"
ACAO_EM_TEXTO = {
    "abrir": "A abertura de uma janela começou e não foi confirmada",
    "digitar": "A linha digitada numa janela começou e não foi confirmada",
    "commit": "A execução de um bloco de commit começou e não foi confirmada",
}


class Retomada:
    def __init__(self, amb, janelas):
        self.amb = amb
        self.janelas = janelas

    def resolver_acao(self):
        """A ação iniciada e não confirmada: repetir, dar como feita (digitar e commit) ou parar.
        The started, unconfirmed action: repeat, count it as done (type and commit) or stop."""
        amb, d = self.amb, self.amb.d
        acao = d["acao"]
        opcoes = {"repetir": "Repetir a ação (pode duplicar o que a queda já fez)"}
        if acao["tipo"] != "abrir":
            opcoes["seguir"] = "Dar a ação como feita e seguir"
        opcoes["parar"] = PARAR
        linhas = [f"{ACAO_EM_TEXTO[acao['tipo']]} ({acao['janela']})."]
        resposta = amb.perguntar(TITULO_DA_ACAO, linhas, opcoes)
        if resposta == "parar":
            amb.parar("ação não confirmada")
            return
        if resposta == "seguir":
            self._dar_como_feita(acao)
        d["acao"] = None
        amb.salvar()

    def _dar_como_feita(self, acao):
        d = self.amb.d
        if acao["tipo"] == "commit":
            d["bloco"] += 1
            return
        for job in d["esperando"]:
            if job["janela"] == acao["janela"]:
                job["linha"] = None

    def conferir_janelas(self):
        """False se o usuário mandou parar; as janelas mortas sem entrega são reabertas ou param a issue.
        False if the user said to stop; dead windows without a delivery are reopened or stop the issue."""
        for job in list(self.amb.d["esperando"]):
            if self._morta_sem_entrega(job) and not self._decidir(job):
                return False
        return True

    def _morta_sem_entrega(self, job):
        janela = self.amb.d["janelas"][job["janela"]]
        if janela["ident"] is None or self.amb.adaptador.vivo(janela["ident"]):
            return False
        entrega = caminho_entrega(job["no"], job["agente"], job["tarefa"], job["rodada"])
        return not os.path.lexists(Path(janela["worktree"]) / entrega)

    def _decidir(self, job):
        amb, d = self.amb, self.amb.d
        opcoes = {"reabrir": "Abrir o agente de novo, com uma rodada nova", "parar": PARAR}
        linhas = [f"A janela de {job['agente']} ({job['no']}) fechou sem deixar a entrega."]
        if amb.perguntar(TITULO_DA_JANELA, linhas, opcoes) == "parar":
            amb.parar(f"janela de {job['agente']} fechada sem entrega")
            return False
        janela = d["janelas"][job["janela"]]
        amb.evento("janela_abandonada", janela=job["janela"], ident=janela["ident"],
                   causa=amb.adaptador.causa_da_saida(janela["ident"]))
        janela["ident"] = None
        d["esperando"].remove(job)
        self.janelas.nova_rodada(job, janela, "reaberta")
        return True
