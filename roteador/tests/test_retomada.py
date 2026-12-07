"""Retomada do núcleo (briefing 2d-4b, R20; invariante I7).
Core resumption (briefing 2d-4b, R20; invariant I7).

Um `Roteador` novo, criado do estado gravado, continua de onde o outro parou. Os falsos (adaptador,
git, interface, relógio) sobrevivem ao corte, como o mundo de fora sobreviveria a uma queda.
A new `Roteador`, created from the recorded state, goes on from where the other stopped. The
fakes (adapter, git, interface, clock) survive the cut, as the outside world would survive a crash.
"""
import json
import unittest

from roteador.tests.apoio_issue import assinatura, montar, passos_ate_o_fim
from roteador.tests.falsos import bloco, ok, silencio
from roteador.tests.test_nucleo_basico import Base

TITULO_DA_ACAO = "Ação não confirmada"
TITULO_DA_JANELA = "Janela fechada sem entrega"


class Queda(Exception):
    """A queda simulada do roteador, no meio de um efeito / The simulated router crash, mid-effect."""


def normalizado(cenario):
    """O estado sem o que varia de uma execução para a outra: o `momento` (vem do relógio, que anda
    com quem espera), a `sessao` (sorteada) e a pasta temporária do cenário.
    The state without what varies from one run to the other: `momento` (comes from the clock, which
    moves with whoever waits), `sessao` (drawn at random) and the scenario's temporary folder."""
    # No JSON a barra invertida do Windows vem escapada; o caminho entra escapado também.
    # In JSON the Windows backslash comes escaped; the path goes in escaped too.
    raiz = json.dumps(str(cenario.git.raiz))[1:-1]
    texto = json.dumps(cenario.roteador.dados, sort_keys=True).replace(raiz, "<git>")
    dados = json.loads(texto)
    for janela in dados["janelas"].values():
        janela.update(momento=None, sessao=None)
    return dados


class CorteEmCadaPasso(Base):
    def aberturas(self, cenario):
        return [op[2] for op in cenario.adaptador.operacoes if op[0] == "abrir"]

    def test_a_issue_cortada_em_cada_passo_termina_igual_e_sem_abrir_janela_a_mais(self):
        referencia = montar(self)
        passos = passos_ate_o_fim(referencia)
        esperados = assinatura(referencia.eventos())
        abertas = self.aberturas(referencia)
        self.assertGreater(passos, 100)
        for corte in range(passos + 1):
            with self.subTest(corte=corte):
                cenario = montar(self)
                for _ in range(corte):
                    cenario.roteador.passo()
                cenario.roteador = cenario.novo_roteador()
                self.assertEqual(cenario.roteador.rodar(), "concluida")
                self.assertEqual(assinatura(cenario.eventos()), esperados)
                self.assertEqual(self.aberturas(cenario), abertas)

    def test_o_estado_final_do_corte_e_o_mesmo_da_execucao_sem_corte(self):
        referencia = montar(self)
        passos = passos_ate_o_fim(referencia)
        for corte in (1, passos // 3, passos // 2, passos - 1):
            with self.subTest(corte=corte):
                cenario = montar(self)
                for _ in range(corte):
                    cenario.roteador.passo()
                cenario.roteador = cenario.novo_roteador()
                cenario.roteador.rodar()
                self.assertEqual(normalizado(cenario), normalizado(referencia))


class JanelaViva(Base):
    def test_a_retomada_com_janela_viva_nao_pergunta_e_nao_abre_nada(self):
        self.cenario(roteiro={("spec", "analista-spec", None, 1): silencio()})
        for _ in range(2):
            self.c.roteador.passo()
        self.assertEqual(len(self.c.adaptador.janelas), 1)
        self.c.roteador = self.c.novo_roteador()
        for _ in range(5):
            self.c.roteador.passo()
        self.assertEqual(len(self.c.adaptador.janelas), 1)
        self.assertEqual(self.c.interface.perguntadas, [])
        self.assertNotIn("janela_abandonada", [e["tipo"] for e in self.c.eventos()])


class JanelaMorta(Base):
    def abrir_e_matar(self, roteiro):
        self.cenario(roteiro=roteiro, respostas=self.respostas)
        for _ in range(2):
            self.c.roteador.passo()
        self.c.adaptador.janelas["j1"]["aberta"] = False

    respostas = ()

    def test_janela_morta_com_entrega_estavel_e_processada_sem_perguntar(self):
        self.abrir_e_matar({("spec", "analista-spec", None, 1): ok()})
        self.c.roteador = self.c.novo_roteador()
        self.c.rodar_ate("contrato")
        self.assertEqual(self.c.interface.perguntadas, [])
        self.assertEqual(len(self.c.adaptador.janelas), 1)

    def test_janela_morta_sem_entrega_chama_o_usuario_e_reabrir_abre_uma_rodada_nova(self):
        self.respostas = [(TITULO_DA_JANELA, "reabrir")]
        self.abrir_e_matar({("spec", "analista-spec", None, 1): silencio()})
        self.c.roteador = self.c.novo_roteador()
        self.c.rodar_ate("contrato")
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["reabrir", "parar"])
        self.assertTrue(any("analista-spec" in linha for linha in linhas))
        titulos = [op[2] for op in self.c.adaptador.operacoes if op[0] == "abrir"]
        self.assertEqual(titulos, ["42-spec-analista-spec"] * 2)
        self.assertEqual(self.c.roteador.dados["rodadas"]["analista-spec|"], 2)
        self.assertEqual(len([e for e in self.c.eventos() if e["tipo"] == "janela_abandonada"]), 1)
        self.assertInterfaceSemSobras()

    def test_a_causa_da_saida_do_adaptador_vai_no_evento_janela_abandonada(self):
        """O Orca diz por que a janela fechou (`exited`, `operator_close` ou `desconhecido`); o tmux, None.
        Orca says why the window closed; tmux says None (2d-5b)."""
        for causa in ("operator_close", None):
            with self.subTest(causa=causa):
                self.respostas = [(TITULO_DA_JANELA, "reabrir")]
                self.abrir_e_matar({("spec", "analista-spec", None, 1): silencio()})
                self.c.adaptador.causas["j1"] = causa
                self.c.roteador = self.c.novo_roteador()
                self.c.rodar_ate("contrato")
                (evento,) = [e for e in self.c.eventos() if e["tipo"] == "janela_abandonada"]
                self.assertIn("causa", evento)
                self.assertEqual(evento["causa"], causa)

    def test_janela_morta_sem_entrega_e_parar_encerra_sem_abrir_nada_e_pergunta_de_novo(self):
        self.respostas = [(TITULO_DA_JANELA, "parar"), (TITULO_DA_JANELA, "reabrir")]
        self.abrir_e_matar({("spec", "analista-spec", None, 1): silencio()})
        self.c.roteador = self.c.novo_roteador()
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(len(self.c.adaptador.janelas), 1)
        self.assertEqual(len(self.c.roteador.dados["esperando"]), 1)
        self.c.roteador.liberar()
        self.c.rodar_ate("contrato")
        self.assertInterfaceSemSobras()


class AcaoNaoConfirmada(Base):
    def cair_depois_de(self, operacao):
        """Faz o adaptador executar `operacao` de verdade e cair em seguida / Makes the adapter run `operacao` for real, then crash."""
        original = getattr(self.c.adaptador, operacao)

        def executa_e_cai(*argumentos):
            original(*argumentos)
            raise Queda()

        setattr(self.c.adaptador, operacao, executa_e_cai)
        return original

    def test_abertura_iniciada_e_nao_confirmada_chama_o_usuario_em_vez_de_repetir(self):
        self.cenario(respostas=[(TITULO_DA_ACAO, "parar"), (TITULO_DA_ACAO, "repetir")])
        original = self.cair_depois_de("abrir")
        with self.assertRaises(Queda):
            self.c.rodar_ate("contrato")
        self.c.adaptador.abrir = original
        self.c.roteador = self.c.novo_roteador()
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(len(self.c.adaptador.janelas), 1)
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["repetir", "parar"])
        self.assertIsNotNone(self.c.roteador.dados["acao"])
        self.c.roteador.liberar()
        self.c.rodar_ate("contrato")
        self.assertEqual(len(self.c.adaptador.janelas), 2)
        self.assertIsNone(self.c.roteador.dados["acao"])
        self.assertInterfaceSemSobras()

    def digitar_e_cair(self, resposta):
        self.cenario(respostas=[(TITULO_DA_ACAO, resposta)])
        original = self.cair_depois_de("digitar")
        with self.assertRaises(Queda):
            self.c.rodar_ate("juncao")
        self.c.adaptador.digitar = original
        self.c.roteador = self.c.novo_roteador()
        self.c.rodar_ate("juncao")
        self.assertInterfaceSemSobras()
        return [op for op in self.c.adaptador.operacoes if op[0] == "digitar"]

    def test_digitacao_iniciada_e_nao_confirmada_pode_ser_dada_como_feita(self):
        digitadas = self.digitar_e_cair("seguir")
        self.assertEqual(len(digitadas), 1)
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["repetir", "seguir", "parar"])

    def test_digitacao_iniciada_e_nao_confirmada_pode_ser_repetida(self):
        digitadas = self.digitar_e_cair("repetir")
        self.assertEqual(len(digitadas), 2)
        self.assertEqual(digitadas[0][1:], digitadas[1][1:])


class CommitNaoConfirmado(Base):
    """A queda dentro de `git.executar_commit`: o falso executa o commit e cai em seguida.
    The crash inside `git.executar_commit`: the fake runs the commit and crashes right after."""

    def cair_no_commit(self, respostas):
        self.cenario(respostas=[("Estrutura do projeto", "nao"), *respostas])
        self.c.git.blocos = [bloco("feat: a", "git commit -m a"), bloco("feat: b", "git commit -m b")]
        original = self.c.git.executar_commit

        def executa_e_cai(bloco_do_commit):
            original(bloco_do_commit)
            raise Queda()

        self.c.git.executar_commit = executa_e_cai
        with self.assertRaises(Queda):
            self.c.roteador.rodar()
        self.c.git.executar_commit = original
        self.c.roteador = self.c.novo_roteador()

    def commits(self):
        return [i[1] for i in self.c.git.log if i[0] == "commit"]

    def test_queda_dentro_do_commit_chama_o_usuario_em_vez_de_repetir_o_commit(self):  # L8
        self.cair_no_commit([("Bloco de commit 1 de 2", "executar"), (TITULO_DA_ACAO, "parar")])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        titulo, linhas, opcoes = self.c.interface.perguntadas[-1]
        self.assertEqual(titulo, TITULO_DA_ACAO)
        self.assertEqual(list(opcoes), ["repetir", "seguir", "parar"])
        self.assertEqual(len(self.commits()), 1)
        self.assertEqual(self.c.roteador.dados["acao"]["tipo"], "commit")
        self.assertEqual(self.c.roteador.dados["bloco"], 0)
        self.assertInterfaceSemSobras()

    def test_dar_o_commit_como_feito_segue_para_o_bloco_seguinte_sem_perguntar_o_mesmo_de_novo(self):  # L9
        self.cair_no_commit([
            ("Bloco de commit 1 de 2", "executar"), (TITULO_DA_ACAO, "seguir"), ("Bloco de commit 2 de 2", "pular"),
        ])
        self.assertEqual(self.c.roteador.rodar(), "concluida")
        self.assertEqual(self.c.roteador.dados["bloco"], 2)
        self.assertEqual(len(self.commits()), 1)
        self.assertInterfaceSemSobras()


if __name__ == "__main__":
    unittest.main()
