"""Testes do núcleo do roteador, parte básica (briefing 2d-4a, R1 a R8).
Tests for the router core, basic part (briefing 2d-4a, R1 to R8).

Cada caso roda uma issue com os falsos de `falsos.py`: adaptador, agentes de roteiro,
git, planejador, interface com respostas programadas e relógio que só anda quando mandam.
Each case runs an issue with the fakes of `falsos.py`: adapter, scripted agents, git,
planner, interface with programmed answers and a clock that only moves when told to.
"""
import os
import re
import unittest
from pathlib import Path

from roteador import caixa, entrega, lancador, mensagens, perfis
from roteador.estado import EstadoInvalido, EstadoRecusado
from roteador.nucleo import INTERVALO_S
from roteador.tests.apoio import (
    MOTIVO_SEM_ALARME, MOTIVO_SEM_FIFO, PODE_CRIAR_LINK, RAIZ, TEM_ALARME, TEM_FIFO, com_prazo,
)
from roteador.tests.falsos import Cenario, depois, invalida, metades, ok, silencio

SEGURA = re.compile(r"[A-Za-z0-9 .,:/_-]+")
ATE_A_CONFERENCIA = [
    "spec", "contrato", "tarefas", "validar-faixas", "testes-aceite", "executores", "juncao",
    "conferencia",
]


class Base(unittest.TestCase):
    def cenario(self, **argumentos):
        self.c = Cenario(self, **argumentos)
        return self.c

    def arquivo(self, pasta, relativo):
        return (Path(pasta) / relativo).read_text(encoding="utf-8")

    def assertInterfaceSemSobras(self):
        self.assertEqual(self.c.interface.respostas, [])

    def assertLinhasSeguras(self):
        for linha in self.c.adaptador.linhas:
            self.assertRegex(linha, SEGURA)
            self.assertTrue(SEGURA.fullmatch(linha), linha)
            self.assertNotIn("RESUMO-", linha)


class CaminhoFeliz(Base):
    def setUp(self):
        self.cenario().rodar_ate("revisao")
        self.ops = self.c.adaptador.operacoes

    def test_etapas_na_ordem_do_grafo_com_um_snapshot_antes_de_cada_uma(self):
        self.assertEqual(self.c.snapshots(), ATE_A_CONFERENCIA)

    def test_o_plano_e_lido_uma_vez_e_as_faixas_preparadas_uma_vez(self):
        self.assertEqual(self.c.planejador.chamadas, [self.c.git.worktree_da_issue()])
        self.assertEqual([i for i in self.c.git.log if i[0] == "preparar_faixas"],
                         [("preparar_faixas", ("api", "tela"))])

    def test_cada_agente_do_no_abre_com_rodada_1_e_o_qa_reaproveita_a_janela(self):
        titulos = [op[2] for op in self.ops if op[0] == "abrir"]
        self.assertEqual(titulos, [
            "42-spec-analista-spec", "42-contrato-arquiteto", "42-tarefas-orquestrador",
            "42-testes-aceite-qa", "42-executor-backend-T-001", "42-executor-frontend-T-003",
        ])
        abertura_do_qa = next(op[1] for op in self.ops if op[0] == "abrir" and op[2].endswith("-qa"))
        conferencia = [op for op in self.ops if op[0] == "digitar" and "conferencia-qa" in op[2]]
        self.assertEqual([op[1] for op in conferencia], [abertura_do_qa])

    def test_as_faixas_abrem_em_paralelo_antes_de_qualquer_mensagem_de_executor(self):
        ops = [op for op in self.ops if op[0] != "conferir"]
        abertas = [i for i, op in enumerate(ops) if op[0] == "abrir" and "executor" in op[2]]
        self.assertEqual(abertas[1] - abertas[0], 1)
        primeira = next(i for i, op in enumerate(ops) if op[0] == "digitar")
        self.assertGreater(primeira, abertas[1])

    def test_a_tarefa_seguinte_da_faixa_vai_por_mensagem_para_a_mesma_janela(self):
        backend = next(op[1] for op in self.ops if op[0] == "abrir" and op[2].endswith("backend-T-001"))
        mensagens_do_backend = [op for op in self.ops if op[0] == "digitar" and op[1] == backend]
        self.assertEqual(len(mensagens_do_backend), 1)
        self.assertIn("executor-backend-T-002-r1.md", mensagens_do_backend[0][2])

    def test_cada_executor_trabalha_na_worktree_da_propria_faixa(self):
        pastas = {self.c.adaptador.janelas[op[1]]["titulo"]: self.c.adaptador.janelas[op[1]]["pasta"]
                  for op in self.ops if op[0] == "abrir"}
        self.assertEqual(pastas["42-executor-backend-T-001"], self.c.git.raiz / "faixa-api")
        self.assertEqual(pastas["42-executor-frontend-T-003"], self.c.git.raiz / "faixa-tela")
        self.assertEqual(pastas["42-spec-analista-spec"], self.c.git.worktree_da_issue())

    def test_o_arquivo_de_instrucao_cita_entradas_e_o_caminho_da_entrega(self):
        texto = self.arquivo(self.c.git.raiz / "faixa-api", ".orquestra/roteador/executor-backend-T-001-r1.md")
        self.assertIn("- spec.md", texto)
        self.assertIn(entrega.caminho_entrega("executor", "backend", "T-001", 1), texto)

    def test_conferencia_de_cada_faixa_depois_de_cada_tarefa_concluida(self):
        confere = [i for i in self.c.git.log if i[0] == "conferir_faixa"]
        self.assertEqual(sorted(confere), sorted([
            ("conferir_faixa", "api", ("T-001",)), ("conferir_faixa", "api", ("T-001", "T-002")),
            ("conferir_faixa", "tela", ("T-003",)),
        ]))

    def test_rodadas_por_agente_e_tarefa(self):
        d = self.c.roteador.dados
        self.assertEqual(d["rodadas"]["qa|"], 2)
        self.assertEqual(d["rodadas"]["backend|T-002"], 1)
        self.assertEqual(d["voltas"], {})

    def test_toda_linha_digitada_e_toda_abertura_ficam_na_lista_segura(self):
        self.assertGreaterEqual(len(self.c.adaptador.linhas), 8)
        self.assertLinhasSeguras()

    def test_os_eventos_registram_etapas_aberturas_e_entregas(self):
        tipos = [e["tipo"] for e in self.c.eventos()]
        for tipo in ("etapa", "abriu", "digitou", "entrega"):
            self.assertIn(tipo, tipos)
        entrega_do_qa = next(e for e in self.c.eventos() if e["tipo"] == "entrega" and e["no"] == "conferencia")
        self.assertEqual(entrega_do_qa["status"], "aprovado")


class PerfilDaCaixaAntesDeAbrir(Base):
    """A conferência do perfil roda antes de cada abertura, na pasta da janela (2d-5a, 1.3).
    The profile check runs before each opening, in the window's folder (2d-5a, 1.3)."""

    def test_cada_abertura_e_precedida_da_conferencia_do_perfil_da_cli_do_agente(self):
        self.cenario().rodar_ate("tarefas")
        ops = self.c.adaptador.operacoes
        aberturas = [i for i, op in enumerate(ops) if op[0] == "abrir"]
        self.assertTrue(aberturas)
        for i in aberturas:
            self.assertEqual(ops[i - 1][0], "conferir", ops[i - 1:i + 1])
        primeira = self.c.conferidor.chamadas[0]
        self.assertEqual(primeira, (self.c.ai_jail, self.c.git.worktree_da_issue(),
                                    self.c.catalogo["analista-spec"].cli))

    def test_a_conferencia_nao_roda_quando_so_se_digita_na_janela_aberta(self):
        self.cenario().rodar_ate("revisao")
        ops = self.c.adaptador.operacoes
        self.assertEqual(len(self.c.conferidor.chamadas), sum(op[0] == "abrir" for op in ops))

    def test_perfil_recusado_nao_abre_nada_e_deixa_o_erro_subir_sem_marca_de_acao(self):
        self.cenario()
        self.c.conferidor.excecao = caixa.PerfilDaCaixa("sem perfil; rode: ai-jail configure claude")
        with self.assertRaises(caixa.PerfilDaCaixa):
            self.c.roteador.rodar()
        self.assertEqual([op for op in self.c.adaptador.operacoes if op[0] == "abrir"], [])
        self.assertIsNone(self.c.roteador.dados["acao"])
        self.assertFalse((self.c.estado.pasta / "trava").exists())

    def test_depois_de_corrigir_o_perfil_a_mesma_issue_segue(self):
        self.cenario()
        self.c.conferidor.excecao = caixa.PerfilDaCaixa("sem perfil")
        with self.assertRaises(caixa.PerfilDaCaixa):
            self.c.roteador.rodar()
        self.c.conferidor.excecao = None
        self.c.rodar_ate("contrato")
        self.assertEqual(self.c.roteador.etapa, "contrato")


class AgentMdDoAntigravityAntesDeAbrir(Base):
    """O `agent.md` é gravado, conferido pelo sha256 e só então a janela abre (2d-5a, 1.4).
    The `agent.md` is written, checked by sha256 and only then does the window open (2d-5a, 1.4)."""

    def setUp(self):
        self.cenario().rodar_ate("docstrings")
        self.agent_md = self.c.home.joinpath(*perfis.partes_do_agente_agy(self.c.catalogo["docstrings"]))
        self.abertas_antes = len([op for op in self.c.adaptador.operacoes if op[0] == "abrir"])

    def tentar_abrir(self):
        for _ in range(200):
            self.c.roteador.passo()

    def abrir_docstrings(self):
        while not [op for op in self.c.adaptador.operacoes if op[0] == "abrir" and "docstrings" in op[2]]:
            self.assertTrue(self.c.roteador.passo())

    def test_sem_mexida_o_agent_md_fica_gravado_com_o_conteudo_certo_e_a_janela_abre(self):
        self.abrir_docstrings()
        esperado = perfis.arquivo_de_agente_agy(self.c.catalogo["docstrings"], RAIZ)
        self.assertEqual(self.agent_md.read_text(encoding="utf-8"), esperado)

    def test_agent_md_trocado_entre_a_gravacao_e_a_abertura_levanta_e_nao_abre_nada(self):
        self.c.conferidor.gancho = lambda ai_jail, pasta, cli: (
            self.agent_md.write_text("papel adulterado", encoding="utf-8") if cli == "agy" else None)
        with self.assertRaises(lancador.AgenteAlterado):
            self.tentar_abrir()
        self.assertEqual(len([op for op in self.c.adaptador.operacoes if op[0] == "abrir"]), self.abertas_antes)
        self.assertIsNone(self.c.roteador.dados["acao"])

    def test_agent_md_apagado_entre_a_gravacao_e_a_abertura_tambem_levanta(self):
        self.c.conferidor.gancho = lambda ai_jail, pasta, cli: self.agent_md.unlink() if cli == "agy" else None
        with self.assertRaises(lancador.AgenteAlterado):
            self.tentar_abrir()

    @unittest.skipUnless(PODE_CRIAR_LINK, "link simbólico / symlink")
    def test_agent_md_virado_link_entre_a_gravacao_e_a_abertura_tambem_levanta(self):
        def troca(ai_jail, pasta, cli):
            if cli == "agy":
                alvo = self.agent_md.parent / "outro.md"
                alvo.write_bytes(self.agent_md.read_bytes())
                self.agent_md.unlink()
                self.agent_md.symlink_to(alvo)
        self.c.conferidor.gancho = troca
        with self.assertRaises(lancador.AgenteAlterado):
            self.tentar_abrir()

    @unittest.skipUnless(TEM_FIFO, MOTIVO_SEM_FIFO)
    @unittest.skipUnless(TEM_ALARME, MOTIVO_SEM_ALARME)
    def test_agent_md_virado_fifo_entre_a_gravacao_e_a_abertura_levanta_sem_travar(self):
        def troca(ai_jail, pasta, cli):
            if cli == "agy":
                self.agent_md.unlink()
                os.mkfifo(self.agent_md)
        self.c.conferidor.gancho = troca
        with com_prazo(10), self.assertRaises(lancador.AgenteAlterado):
            self.tentar_abrir()
        self.assertEqual(len([op for op in self.c.adaptador.operacoes if op[0] == "abrir"]), self.abertas_antes)

    def test_a_mensagem_do_erro_diz_que_um_agente_mexeu_no_papel_de_outro(self):
        self.c.conferidor.gancho = lambda ai_jail, pasta, cli: (
            self.agent_md.write_text("x", encoding="utf-8") if cli == "agy" else None)
        with self.assertRaises(lancador.AgenteAlterado) as erro:
            self.tentar_abrir()
        self.assertIn("agent.md", str(erro.exception))
        self.assertIn("docstrings", str(erro.exception))


class EstadoGravadoACadaDecisao(Base):
    def test_o_estado_em_disco_e_sempre_o_da_memoria(self):
        self.cenario()
        for _ in range(400):
            if self.c.roteador.etapa == "revisao":
                break
            self.c.roteador.passo()
            self.assertEqual(self.c.estado.ler(), self.c.roteador.dados)
        self.assertEqual(self.c.roteador.etapa, "revisao")

    def test_o_estado_novo_nasce_na_primeira_etapa_do_grafo(self):
        self.cenario()
        self.assertEqual(self.c.roteador.etapa, "spec")
        self.assertEqual(self.c.roteador.fase, "inicio")


class VoltaDaConferencia(Base):
    def setUp(self):
        self.cenario(roteiro={
            ("conferencia", "qa", None, 2): ok(status="reprovado", devolver_para=["T-002"]),
        })
        self.c.rodar_ate("revisao")

    def test_recomeca_pelo_executor_junta_e_confere_de_novo(self):
        self.assertEqual(self.c.snapshots(), [*ATE_A_CONFERENCIA, "executores", "juncao", "conferencia"])

    def test_so_a_faixa_da_tarefa_devolvida_volta(self):
        self.assertEqual([i for i in self.c.git.log if i[0] == "preparar_volta"], [("preparar_volta", "api")])
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-002": 1})

    def test_o_executor_recebe_a_tarefa_com_o_relatorio_na_mesma_janela_e_rodada_nova(self):
        self.assertIn(("backend", "T-002", 2), [(a, t, r) for _, a, t, r in self.c.adaptador.agentes])
        texto = self.arquivo(self.c.git.raiz / "faixa-api", ".orquestra/roteador/executor-backend-T-002-r2.md")
        relatorio = self.c.git.worktree_da_issue() / ".orquestra/detalhes/conferencia-qa-issue-r2.md"
        self.assertIn(f"- {relatorio}", texto)
        self.assertIn("voltou", texto)

    def test_so_a_tarefa_devolvida_e_refeita(self):
        refeitas = [(a, t, r) for _, a, t, r in self.c.adaptador.agentes if a in ("backend", "frontend")]
        self.assertEqual(sorted(refeitas), [("backend", "T-001", 1), ("backend", "T-002", 1),
                                             ("backend", "T-002", 2), ("frontend", "T-003", 1)])

    def test_o_qa_confere_de_novo_na_rodada_3(self):
        self.assertIn(("conferencia", "qa", None, 3), self.c.adaptador.agentes)

    def test_a_conferencia_da_faixa_na_volta_so_olha_a_tarefa_refeita(self):
        confere = [i for i in self.c.git.log if i[0] == "conferir_faixa" and i[1] == "api"]
        self.assertEqual(confere[-1], ("conferir_faixa", "api", ("T-002",)))

    def test_linhas_digitadas_seguem_seguras(self):
        self.assertLinhasSeguras()


class VoltaParaOutraWorktree(Base):
    def test_se_o_git_troca_a_pasta_da_faixa_a_janela_antiga_e_registrada_e_uma_nova_abre(self):
        self.cenario(roteiro={
            ("conferencia", "qa", None, 2): ok(status="reprovado", devolver_para=["T-002"]),
        })
        nova = self.c.git.raiz / "faixa-api-nova"
        nova.mkdir()
        self.c.git.preparar_volta = lambda faixa: nova
        self.c.rodar_ate("revisao")
        abrir = [op for op in self.c.adaptador.operacoes if op[0] == "abrir"]
        self.assertEqual(sum(op[2].endswith("backend-T-002") for op in abrir), 1)
        self.assertEqual(len([e for e in self.c.eventos() if e["tipo"] == "janela_abandonada"]), 1)
        self.assertEqual(self.c.adaptador.janelas[abrir[-1][1]]["pasta"], nova)


class VoltaDaRevisao(Base):
    def test_depois_da_volta_o_trabalho_recomeca_na_conferencia_e_nao_na_revisao(self):
        self.cenario(roteiro={
            ("revisao", "code-reviewer", None, 1): ok(status="reprovado", devolver_para=["T-003"]),
        })
        self.c.rodar_ate("seguranca")
        self.assertEqual(self.c.snapshots()[-6:],
                         ["conferencia", "revisao", "executores", "juncao", "conferencia", "revisao"])
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-003": 1})
        self.assertEqual([i for i in self.c.git.log if i[0] == "preparar_volta"], [("preparar_volta", "tela")])


class FaixaComArquivoForaDaLista(Base):
    def setUp(self):
        self.cenario()
        self.c.git.problemas["api"] = [["arquivo fora da lista: src/x.py\x1b[31m", "teste do QA alterado"]]
        self.c.rodar_ate("revisao")

    def test_a_tarefa_volta_ao_executor_contando_volta(self):
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-001": 1})
        self.assertIn(("backend", "T-001", 2), [(a, t, r) for _, a, t, r in self.c.adaptador.agentes])

    def test_o_relatorio_da_faixa_e_gravado_limpo_e_citado(self):
        relatorio = self.arquivo(self.c.git.raiz / "faixa-api",
                                 ".orquestra/roteador/executor-backend-T-001-r1-faixa.md")
        self.assertIn("arquivo fora da lista: src/x.py", relatorio)
        self.assertIn("teste do QA alterado", relatorio)
        self.assertNotIn("\x1b", relatorio)
        instrucao = self.arquivo(self.c.git.raiz / "faixa-api", ".orquestra/roteador/executor-backend-T-001-r2.md")
        self.assertIn("- .orquestra/roteador/executor-backend-T-001-r1-faixa.md", instrucao)

    def test_nao_prepara_volta_porque_o_executor_corrige_no_mesmo_lugar(self):
        self.assertEqual([i for i in self.c.git.log if i[0] == "preparar_volta"], [])

    def test_a_segunda_conferencia_da_faixa_passa_e_o_trabalho_segue(self):
        confere = [i for i in self.c.git.log if i[0] == "conferir_faixa" and i[1] == "api"]
        self.assertEqual(confere[:2], [("conferir_faixa", "api", ("T-001",))] * 2)


class EntregaEmDuasMetades(Base):
    def test_nao_conta_erro_e_nao_digita_nada_extra(self):
        self.cenario(roteiro={("spec", "analista-spec", None, 1): metades()})
        self.c.rodar_ate("contrato")
        self.assertEqual([e for e in self.c.eventos() if e["tipo"] == "entrega_invalida"], [])
        self.assertEqual(self.c.roteador.dados["erros_de_entrega"], {})
        self.assertEqual([op for op in self.c.adaptador.operacoes if op[0] == "digitar"], [])
        self.assertFalse((self.c.git.worktree_da_issue() / ".orquestra/roteador/spec-analista-spec-issue-r1-erros-1.md").exists())


class EntregaParadaPoucoTempo(Base):
    def test_entrega_igual_em_duas_leituras_so_e_lida_depois_de_estabilidade_s(self):
        # A entrega fica inteira e parada desde que o agente grava. As leituras seguintes veem o
        # mesmo arquivo, mas com menos de estabilidade_s entre elas: ainda não vale ler.
        # The delivery is whole and still from the moment the agent writes it. The next looks see
        # the same file, but with less than estabilidade_s between them: not yet worth reading.
        gravou = []

        def grava_e_anota(fake, ctx):
            gravou.append(fake.relogio.agora())
            ok()(fake, ctx)

        self.cenario(roteiro={("spec", "analista-spec", None, 1): grava_e_anota})
        limite = self.c.grafo.limites.estabilidade_s
        self.assertGreater(limite, INTERVALO_S)
        self.c.rodar_ate("contrato")
        lida_em = next(e["momento"] for e in self.c.eventos() if e["tipo"] == "entrega" and e["no"] == "spec")
        self.assertGreaterEqual(lida_em - gravou[0], limite)


class EntregaInvalida(Base):
    def test_uma_invalida_seguida_de_uma_valida_nao_conta_volta(self):
        self.cenario(roteiro={("executor", "backend", "T-001", 1): [invalida("{a"), ok()]})
        self.c.rodar_ate("juncao")
        d = self.c.roteador.dados
        self.assertEqual(d["voltas"], {})
        self.assertEqual(d["rodadas"]["backend|T-001"], 1)
        self.assertEqual(d["erros_de_entrega"]["executor-api"], 0)
        faixa = self.c.git.raiz / "faixa-api"
        erros = self.arquivo(faixa, ".orquestra/roteador/executor-backend-T-001-r1-erros-1.md")
        self.assertTrue(erros.startswith(entrega.TITULO_DOS_ERROS))
        rodada = mensagens.Rodada("42", "executor", "backend", "T-001", 1)
        digitadas = [op[2] for op in self.c.adaptador.operacoes if op[0] == "digitar" and "T-001" in op[2]]
        self.assertEqual(digitadas, [mensagens.linha_de_erros(rodada, 1)])
        self.assertEqual(len([e for e in self.c.eventos() if e["tipo"] == "entrega_invalida"]), 1)
        self.assertLinhasSeguras()

    def test_a_mesma_versao_invalida_nao_gera_um_segundo_erro(self):
        self.cenario(roteiro={("executor", "backend", "T-001", 1): [invalida("{a"), silencio(), ok()]})
        self.c.rodar_ate("executores")
        for _ in range(60):
            self.c.roteador.passo()
        self.assertEqual(len([e for e in self.c.eventos() if e["tipo"] == "entrega_invalida"]), 1)

    def test_tres_invalidas_seguidas_chamam_o_usuario_e_mais_uma_chance_segue(self):
        self.cenario(
            roteiro={("executor", "backend", "T-001", 1): [invalida("{a"), invalida("{bb"), invalida("{ccc"), ok()]},
            respostas=[("Entregas inválidas", "mais_uma_chance")],
        )
        self.c.rodar_ate("juncao")
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["mais_uma_chance", "parar"])
        self.assertTrue(any("T-001" in linha for linha in linhas))
        self.assertEqual(self.c.roteador.dados["voltas"], {})
        self.assertInterfaceSemSobras()

    def test_tres_invalidas_e_parar_encerra_e_rodar_de_novo_pergunta_outra_vez(self):
        self.cenario(
            roteiro={("executor", "backend", "T-001", 1): [invalida("{a"), invalida("{bb"), invalida("{ccc"), ok()]},
            respostas=[("Entregas inválidas", "parar"), ("Entregas inválidas", "mais_uma_chance")],
        )
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertIsNotNone(self.c.roteador.dados["parada"])
        self.assertEqual(self.c.estado.ler()["parada"], self.c.roteador.dados["parada"])
        self.c.roteador.liberar()
        self.c.rodar_ate("juncao")
        self.assertInterfaceSemSobras()
        self.assertIsNone(self.c.roteador.dados["parada"])

    def test_depois_de_mais_uma_chance_o_contador_zera_e_a_pergunta_so_volta_apos_outras_tres(self):
        # Seis inválidas seguidas: a pergunta vem na 3a e na 6a, nunca na 4a ou na 5a.
        # Six invalid in a row: the question comes at the 3rd and the 6th, never at the 4th or 5th.
        invalidas = [invalida("{" + "a" * n) for n in range(1, 7)]
        self.cenario(
            roteiro={("executor", "backend", "T-001", 1): [*invalidas, ok()]},
            respostas=[("Entregas inválidas", "mais_uma_chance")] * 2,
        )
        self.assertEqual(self.c.grafo.limites.erros_de_entrega_seguidos, 3)
        self.c.rodar_ate("juncao")
        # A validação das faixas (R13) também grava uma `pergunta`; só a das inválidas entra aqui.
        # The lane validation (R13) also records a `pergunta`; only the invalid-deliveries one counts here.
        sequencia = [e["tipo"] for e in self.c.eventos()
                     if e["tipo"] == "entrega_invalida" or (e["tipo"] == "pergunta" and "inválidas" in e["titulo"])]
        self.assertEqual(sequencia, ["entrega_invalida"] * 2 + ["pergunta"] + ["entrega_invalida"] * 3
                         + ["pergunta", "entrega_invalida"])
        self.assertInterfaceSemSobras()


class VoltasEsgotadas(Base):
    ROTEIRO = {("conferencia", "qa", None, r): ok(status="reprovado", devolver_para=["T-002"]) for r in (2, 3, 4, 5)}

    def test_a_quarta_volta_chama_o_usuario_e_mais_uma_volta_sobe_o_limite(self):
        self.cenario(roteiro=self.ROTEIRO, respostas=[("Voltas esgotadas", "mais_uma_volta")])
        self.c.rodar_ate("revisao")
        d = self.c.roteador.dados
        self.assertEqual(d["voltas"], {"T-002": 4})
        self.assertEqual(d["limites_extra"], {"T-002": 1})
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["mais_uma_volta", "parar"])
        self.assertTrue(any("T-002" in linha for linha in linhas))
        self.assertInterfaceSemSobras()

    def test_tres_voltas_passam_sem_perguntar(self):
        self.cenario(roteiro={k: v for k, v in self.ROTEIRO.items() if k[3] < 5})
        self.c.rodar_ate("revisao")
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-002": 3})
        self.assertEqual(self.c.interface.perguntadas, [])

    def test_parar_nao_conta_a_quarta_volta_e_encerra(self):
        self.cenario(roteiro=self.ROTEIRO, respostas=[("Voltas esgotadas", "parar")])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-002": 3})
        self.assertEqual(self.c.roteador.etapa, "conferencia")


class PrazoEstourado(Base):
    def test_estourou_esperar_e_depois_entrega(self):
        self.cenario(
            roteiro={("spec", "analista-spec", None, 1): depois(1600, ok())},
            respostas=[("Prazo", "esperar")],
        )
        self.c.rodar_ate("contrato")
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["esperar", "parar"])
        self.assertTrue(any("analista-spec" in linha for linha in linhas))
        self.assertInterfaceSemSobras()
        tipos = [e["tipo"] for e in self.c.eventos()]
        self.assertEqual(tipos.count("prazo"), 1)
        # Fechar só depois da entrega final do nó (R15), nunca por causa do prazo.
        # Closing only after the node final delivery (R15), never because of the deadline.
        self.assertLess(tipos.index("prazo"), tipos.index("entrega"))
        self.assertLess(tipos.index("entrega"), tipos.index("fechou"))

    def test_antes_do_prazo_nao_pergunta(self):
        self.cenario(roteiro={("spec", "analista-spec", None, 1): depois(1400, ok())})
        self.c.rodar_ate("contrato")
        self.assertEqual(self.c.interface.perguntadas, [])

    def test_estourou_e_parar_nunca_fecha_a_janela(self):
        self.cenario(
            roteiro={("spec", "analista-spec", None, 1): silencio()},
            respostas=[("Prazo", "parar")],
        )
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertFalse(any(op[0] == "fechar" for op in self.c.adaptador.operacoes))
        self.assertTrue(self.c.adaptador.janelas["j1"]["aberta"])

    def test_o_prazo_conta_da_ultima_mensagem_e_nao_da_abertura(self):
        # O QA abre em testes-aceite e só recebe a conferência depois que o executor leva 1200 s.
        # Da abertura até a entrega passam 2600 s, mais que os 40 min do QA; da mensagem, só 1400 s.
        # Sem a janela guardar o momento da última mensagem, o prazo estouraria sem motivo.
        # The QA opens at testes-aceite and only gets the check after the executor takes 1200 s.
        # From the opening to the delivery it is 2600 s, over the QA's 40 min; from the message,
        # only 1400 s. If the window did not keep the last message time, the deadline would pass
        # for no reason.
        self.cenario(roteiro={
            ("executor", "backend", "T-001", 1): depois(1200, ok()),
            ("conferencia", "qa", None, 2): depois(1400, ok()),
        })
        prazo_s = self.c.catalogo["qa"].prazo_min * 60
        self.assertGreater(1200 + 1400, prazo_s)
        self.assertLess(1400 + 2 * self.c.grafo.limites.estabilidade_s, prazo_s)
        self.c.rodar_ate("revisao")
        self.assertEqual(self.c.interface.perguntadas, [])


class JanelaNaoPronta(Base):
    def test_so_digita_quando_o_adaptador_diz_que_esta_pronto(self):
        self.cenario()
        self.c.adaptador.nao_prontos = 3
        self.c.rodar_ate("revisao")
        self.assertEqual(self.c.adaptador.nao_prontos, 0)
        self.assertEqual(self.c.roteador.dados["voltas"], {})


class DigitacaoRecusada(Base):
    """`digitar` devolvendo False (o Orca com um menu de permissão ou confiança na tela, 2d-5b):
    a linha fica pendente, sem marca de ação, com um só `janela_bloqueada` por rodada, e sai quando
    o adaptador libera. `digitar` returning False (Orca with a permission or trust menu on screen):
    the line stays pending, with no action mark, a single `janela_bloqueada` per round, and goes
    out when the adapter lets it through."""

    def bloqueadas(self):
        return [op for op in self.c.adaptador.operacoes if op[0] == "bloqueado"]

    def eventos_de_bloqueio(self):
        return [e for e in self.c.eventos() if e["tipo"] == "janela_bloqueada"]

    def test_linha_recusada_fica_pendente_sem_marca_e_sai_quando_o_adaptador_libera(self):  # mutação 16
        self.cenario()
        self.c.adaptador.bloqueios = 10 ** 6
        for _ in range(500):
            if len(self.bloqueadas()) >= 3:
                break
            self.c.roteador.passo()
        self.assertGreaterEqual(len(self.bloqueadas()), 3)
        _, ident, linha = self.bloqueadas()[0]
        self.assertEqual({op[1:] for op in self.bloqueadas()}, {(ident, linha)})
        gravado = self.c.estado.ler()
        self.assertIsNone(gravado["acao"])
        self.assertIn(linha, [job["linha"] for job in gravado["esperando"]])
        self.assertNotIn(("digitar", ident, linha), self.c.adaptador.operacoes)
        (evento,) = self.eventos_de_bloqueio()
        job = next(j for j in gravado["esperando"] if j["linha"] == linha)
        self.assertEqual((evento["janela"], evento["agente"], evento["rodada"]),
                         (job["janela"], job["agente"], job["rodada"]))
        self.c.adaptador.bloqueios = 0
        self.c.rodar_ate("revisao")
        self.assertIn(("digitar", ident, linha), self.c.adaptador.operacoes)
        self.assertEqual(len(self.eventos_de_bloqueio()), 1)

    def test_recusa_nao_conta_como_trabalho_feito_no_enviar_pendentes(self):  # mutação 42
        """`enviar_pendentes()` devolve False quando a única coisa que houve foi a recusa: se devolvesse
        True, o laço do núcleo repetiria o `send` sem pausa. `enviar_pendentes()` returns False when the
        only thing that happened was the refusal: if it returned True, the core loop would repeat the
        `send` with no pause."""
        self.cenario()
        self.c.adaptador.bloqueios = 10 ** 6
        for _ in range(500):
            if self.bloqueadas():
                break
            self.c.roteador.passo()
        self.assertTrue(self.bloqueadas())
        antes = len(self.bloqueadas())
        self.assertIs(self.c.roteador.janelas.enviar_pendentes(), False)
        self.assertEqual(len(self.bloqueadas()), antes + 1)
        self.assertEqual([op for op in self.c.adaptador.operacoes if op[0] == "digitar"], [])

    def test_um_evento_por_rodada_bloqueada(self):
        self.cenario()
        adaptador, vistas = self.c.adaptador, set()
        original = adaptador.digitar

        def digitar(ident, linha):
            if linha not in vistas:
                vistas.add(linha)
                adaptador.operacoes.append(("bloqueado", ident, linha))
                return False
            return original(ident, linha)

        adaptador.digitar = digitar
        self.c.rodar_ate("revisao")
        eventos = self.eventos_de_bloqueio()
        self.assertGreaterEqual(len(vistas), 2)
        self.assertEqual(len(eventos), len(vistas))
        self.assertEqual(len({(e["janela"], e["rodada"]) for e in eventos}), len(eventos))


class FaixasPerigosas(Base):
    def test_worktree_de_faixa_que_contem_o_estado_e_recusada(self):
        self.cenario()
        self.c.git.preparar_faixas = lambda plano: {f: self.c.estado.pasta.parent for f in plano.faixas}
        with self.assertRaises(EstadoRecusado):
            self.c.rodar_ate("juncao")

    def test_na_volta_a_pasta_que_contem_o_estado_e_recusada(self):
        self.cenario(roteiro={
            ("conferencia", "qa", None, 2): ok(status="reprovado", devolver_para=["T-002"]),
        })
        self.c.git.preparar_volta = lambda faixa: self.c.estado.pasta.parent
        with self.assertRaises(EstadoRecusado):
            self.c.rodar_ate("revisao")
        faixa = self.c.roteador.dados["faixas"]["api"]
        self.assertEqual(faixa["worktree"], str(self.c.git.raiz / "faixa-api"))

    def test_faixas_diferentes_das_do_plano_levantam_erro_e_nao_registram_nada(self):
        trocas = {
            "faltando": lambda pastas: {"api": pastas["api"]},
            "sobrando": lambda pastas: {**pastas, "extra": pastas["api"]},
        }
        for nome, troca in trocas.items():
            with self.subTest(nome):
                self.cenario()
                original = self.c.git.preparar_faixas
                self.c.git.preparar_faixas = lambda plano, original=original, troca=troca: troca(original(plano))
                with self.assertRaisesRegex(RuntimeError, "faixas diferentes das do plano"):
                    self.c.rodar_ate("juncao")
                self.assertEqual(self.c.roteador.dados["faixas"], {})


class EstadoDeOutraOrigem(Base):
    """I7: o estado gravado só vale para a issue, o repositório e a worktree que o gravaram.
    I7: the recorded state is only valid for the issue, repository and worktree that wrote it."""

    def setUp(self):
        self.cenario()
        self.c.estado.gravar(self.c.roteador.dados)

    def regravar(self, **campos):
        self.c.estado.gravar({**self.c.estado.ler(), **campos})

    def test_o_estado_da_mesma_origem_e_aceito(self):
        self.assertEqual(self.c.novo_roteador().dados, self.c.roteador.dados)

    def test_estado_de_outra_issue_e_recusado(self):
        self.regravar(issue="43")
        with self.assertRaisesRegex(EstadoInvalido, "outra issue"):
            self.c.novo_roteador()

    def test_estado_de_outro_repositorio_e_recusado(self):
        self.regravar(repo="outro-repositorio")
        with self.assertRaisesRegex(EstadoInvalido, "outro repositório"):
            self.c.novo_roteador()

    def test_estado_de_outra_worktree_e_recusado(self):
        self.c.git.issue = self.c.git.raiz / "outra-worktree"
        with self.assertRaisesRegex(EstadoInvalido, "outra worktree"):
            self.c.novo_roteador()


if __name__ == "__main__":
    unittest.main()
