"""Fila de bloqueios pelo contrato (correção do 2d-4b, defeito 1; D2).
Contract block queue (2d-4b fix, defect 1; D2).

Dois executores bloqueados que escolhem "contrato" passam pelo Arquiteto e pelo QA um de cada vez:
o primeiro fica em `bloqueio`, o segundo espera em `fila_de_bloqueios` até a vez dele.
Two blocked executors that choose "contract" go through the Architect and the QA one at a time:
the first stays in `bloqueio`, the second waits in `fila_de_bloqueios` until its turn.
"""
import unittest

from roteador.tests.apoio_fluxo import Fluxo
from roteador.tests.apoio_issue import assinatura, passos_ate_o_fim
from roteador.tests.falsos import Cenario, ok

BLOQUEIOS = {
    ("executor", "backend", "T-001", 1): ok(status="bloqueado", resumo="O contrato da API nao fecha"),
    ("executor", "frontend", "T-003", 1): ok(status="bloqueado", resumo="O contrato da tela nao fecha"),
}
CONTRATO = ("Agente bloqueado", "contrato")
ARQUITETO_R2, QA_R2 = ("contrato", "arquiteto", None, 2), ("testes-aceite", "qa", None, 2)
ARQUITETO_R3, QA_R3 = ("contrato", "arquiteto", None, 3), ("testes-aceite", "qa", None, 3)
# O que precisa ter rodado no fim: os dois bloqueios inteiros e as duas faixas refeitas.
# What must have run by the end: both blocks in full and both lanes redone.
REFEITOS = (
    ARQUITETO_R2, QA_R2, ARQUITETO_R3, QA_R3,
    ("executor", "backend", "T-001", 2), ("executor", "frontend", "T-003", 2), ("executor", "backend", "T-002", 1),
)
RELATORIO_T001 = "executor-backend-T-001-r1.md"
RELATORIO_T003 = "executor-frontend-T-003-r1.md"


class DoisBloqueios(Fluxo):
    def rodar_os_dois_bloqueios(self, **argumentos):
        self.cenario(roteiro=BLOQUEIOS, respostas=[CONTRATO, CONTRATO], **argumentos)
        self.c.rodar_ate("juncao")

    def indice_da_entrega(self, **campos):
        for posicao, evento in enumerate(self.c.eventos()):
            if evento["tipo"] == "entrega" and all(evento.get(k) == v for k, v in campos.items()):
                return posicao
        raise AssertionError(f"entrega {campos} não encontrada")

    def indice_da_etapa(self, etapa):
        return next(i for i, e in enumerate(self.c.eventos()) if e["tipo"] == "etapa" and e["etapa"] == etapa)

    def test_as_duas_faixas_sao_refeitas_e_o_arquiteto_e_o_qa_rodam_duas_vezes_em_ordem(self):
        self.rodar_os_dois_bloqueios()
        agentes = self.c.adaptador.agentes
        for chave in REFEITOS:
            self.assertIn(chave, agentes)
        self.assertEqual(agentes.count(ARQUITETO_R2) + agentes.count(ARQUITETO_R3), 2)
        self.assertLess(self.posicao(ARQUITETO_R2), self.posicao(QA_R2))
        self.assertLess(self.posicao(QA_R2), self.posicao(ARQUITETO_R3))
        self.assertLess(self.posicao(ARQUITETO_R3), self.posicao(QA_R3))
        d = self.c.roteador.dados
        self.assertEqual(d["voltas"], {"T-001": 1, "T-003": 1})
        self.assertIsNone(d["bloqueio"])
        self.assertEqual(d["fila_de_bloqueios"], [])

    def test_a_juncao_so_comeca_depois_de_tudo_isso(self):
        self.rodar_os_dois_bloqueios()
        self.c.roteador.passo()  # `rodar_ate` volta antes de o evento da etapa ser gravado
        juncao = self.indice_da_etapa("juncao")
        for campos in ({"no": "testes-aceite", "rodada": 3}, {"no": "executor", "tarefa": "T-001", "rodada": 2},
                       {"no": "executor", "tarefa": "T-003", "rodada": 2},
                       {"no": "executor", "tarefa": "T-002", "rodada": 1}):
            with self.subTest(**campos):
                self.assertLess(self.indice_da_entrega(**campos), juncao)

    def test_cada_bloqueio_so_chega_a_vez_dele_depois_de_o_anterior_terminar(self):
        self.rodar_os_dois_bloqueios()
        primeiro_qa = self.indice_da_entrega(no="testes-aceite", rodada=2)
        self.assertLess(primeiro_qa, self.indice_da_entrega(no="contrato", rodada=3))
        # A faixa do segundo bloqueio só é refeita depois da vez dele.
        # The second block's lane is only redone after its turn.
        self.assertLess(self.indice_da_entrega(no="testes-aceite", rodada=3),
                        self.indice_da_entrega(no="executor", tarefa="T-003", rodada=2))

    def test_o_relatorio_de_cada_bloqueio_vai_so_para_a_rodada_dele_e_para_o_executor_da_faixa(self):
        self.rodar_os_dois_bloqueios()
        issue = self.c.git.worktree_da_issue()
        for base, certo, errado in (
            ("contrato-arquiteto-issue-r2", RELATORIO_T001, RELATORIO_T003),
            ("testes-aceite-qa-issue-r2", RELATORIO_T001, RELATORIO_T003),
            ("contrato-arquiteto-issue-r3", RELATORIO_T003, RELATORIO_T001),
            ("testes-aceite-qa-issue-r3", RELATORIO_T003, RELATORIO_T001),
        ):
            with self.subTest(base=base):
                texto = self.instrucao(issue, base)
                self.assertIn(certo, texto)
                self.assertNotIn(errado, texto)
        api = self.instrucao(self.c.git.raiz / "faixa-api", "executor-backend-T-001-r2")
        tela = self.instrucao(self.c.git.raiz / "faixa-tela", "executor-frontend-T-003-r2")
        self.assertIn(RELATORIO_T001, api)
        self.assertNotIn(RELATORIO_T003, api)
        self.assertIn(RELATORIO_T003, tela)
        self.assertNotIn(RELATORIO_T001, tela)

    def test_o_segundo_bloqueio_espera_na_fila_enquanto_o_primeiro_esta_em_andamento(self):
        self.cenario(roteiro=BLOQUEIOS, respostas=[CONTRATO, CONTRATO])
        for _ in range(200):
            d = self.c.roteador.dados
            if d["fila_de_bloqueios"]:
                break
            self.c.roteador.passo()
        d = self.c.roteador.dados
        self.assertEqual([b["tarefa"] for b in d["fila_de_bloqueios"]], ["T-003"])
        self.assertEqual(d["bloqueio"]["tarefa"], "T-001")
        self.assertEqual(d["voltas"], {"T-001": 1, "T-003": 1})
        # Nada foi aberto para o da fila: o Arquiteto só tem a rodada do primeiro.
        # Nothing was opened for the queued one: the Architect only has the first block's round.
        self.assertEqual(d["rodadas"]["arquiteto|"], 2)
        self.assertNotIn(ARQUITETO_R3, self.c.adaptador.agentes)


class VoltasNaFila(Fluxo):
    def preparar(self, *respostas):
        self.cenario(roteiro=BLOQUEIOS, respostas=[CONTRATO, CONTRATO, *respostas])
        self.c.roteador.dados["voltas"]["T-003"] = 3
        self.c.roteador.amb.salvar()

    def test_voltas_esgotadas_no_segundo_bloqueio_perguntam_na_escolha_e_parar_nao_enfileira(self):
        self.preparar(("Voltas esgotadas", "parar"))
        self.assertEqual(self.c.roteador.rodar(), "parada")
        titulo, linhas, opcoes = self.c.interface.perguntadas[-1]
        self.assertEqual(list(opcoes), ["mais_uma_volta", "parar"])
        self.assertTrue(any("T-003" in linha for linha in linhas))
        d = self.c.roteador.dados
        self.assertEqual(d["fila_de_bloqueios"], [])
        self.assertEqual(d["bloqueio"]["tarefa"], "T-001")
        self.assertEqual(d["voltas"], {"T-001": 1, "T-003": 3})
        self.assertIn("executor-tela", [job["janela"] for job in d["esperando"]])

    def test_mais_uma_volta_no_segundo_bloqueio_enfileira_e_o_limite_dela_sobe(self):
        self.preparar(("Voltas esgotadas", "mais_uma_volta"))
        self.c.rodar_ate("juncao")
        d = self.c.roteador.dados
        self.assertEqual(d["voltas"], {"T-001": 1, "T-003": 4})
        self.assertEqual(d["limites_extra"], {"T-003": 1})
        self.assertIn(("executor", "frontend", "T-003", 2), self.c.adaptador.agentes)


class ParadaComFila(Fluxo):
    PRECISA = ("contrato", "arquiteto", None, 2)

    def test_parar_com_um_bloqueio_na_fila_e_rodar_de_novo_continua_do_mesmo_ponto(self):
        roteiro = {**BLOQUEIOS, self.PRECISA: ok(status="precisa_de_voce", resumo="Qual formato?")}
        self.cenario(roteiro=roteiro, respostas=[
            CONTRATO, CONTRATO, ("precisa de você", "parar"), ("precisa de você", "parar"),
            ("precisa de você", "responder"), ("Escreva a resposta", "Use JSON."),
        ])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        antes = list(self.c.adaptador.operacoes)
        fila = [b["tarefa"] for b in self.c.roteador.dados["fila_de_bloqueios"]]
        self.assertEqual(fila, ["T-003"])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.adaptador.operacoes, antes)
        self.assertEqual([b["tarefa"] for b in self.c.roteador.dados["fila_de_bloqueios"]], fila)
        self.assertEqual(len(self.aberturas("42-contrato-arquiteto")), 2)
        self.c.roteador.liberar()
        self.c.rodar_ate("juncao")
        d = self.c.roteador.dados
        self.assertEqual(len(self.aberturas("42-contrato-arquiteto")), 3)
        self.assertEqual(d["voltas"], {"T-001": 1, "T-003": 1})
        self.assertEqual(d["fila_de_bloqueios"], [])
        self.assertIsNone(d["bloqueio"])
        self.assertInterfaceSemSobras()


class RetomadaDaFila(Fluxo):
    def montar(self):
        cenario = Cenario(
            self, roteiro=BLOQUEIOS, respostas=[CONTRATO, CONTRATO],
            padrao={"Validar as faixas": "aprovar", "Estrutura do projeto": "nao"},
        )
        return cenario

    def aberturas_do(self, cenario):
        return [op[2] for op in cenario.adaptador.operacoes if op[0] == "abrir"]

    def test_a_issue_cortada_em_cada_passo_termina_igual_e_sem_janela_a_mais(self):
        referencia = self.montar()
        passos = passos_ate_o_fim(referencia)
        esperados = assinatura(referencia.eventos())
        abertas = self.aberturas_do(referencia)
        self.assertEqual(referencia.roteador.etapa, "fim")
        # A referência precisa ser a execução certa, senão o corte compara um erro com ele mesmo.
        # The reference must be the right run, or the cut compares a defect with itself.
        for chave in REFEITOS:
            self.assertIn(chave, referencia.adaptador.agentes)
        self.assertGreater(passos, 50)
        for corte in range(passos + 1):
            with self.subTest(corte=corte):
                cenario = self.montar()
                for _ in range(corte):
                    cenario.roteador.passo()
                cenario.roteador = cenario.novo_roteador()
                self.assertEqual(cenario.roteador.rodar(), "concluida")
                self.assertEqual(assinatura(cenario.eventos()), esperados)
                self.assertEqual(self.aberturas_do(cenario), abertas)


if __name__ == "__main__":
    unittest.main()
