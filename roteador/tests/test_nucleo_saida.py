"""Testes da saída do núcleo do roteador, parte 2 (briefing 2d-4b, R15 a R18; R19 e R21 nos grupos).
Tests for the router core exit, part 2 (briefing 2d-4b, R15 to R18; R19 and R21 within the groups).

Fechamento das janelas, a pergunta da documentação, o Gate e os commits.
Closing the windows, the documentation question, the Gate and the commits.
"""
import unittest

from roteador.tests.apoio_fluxo import Fluxo
from roteador.tests.falsos import bloco, ok, pede, silencio


# --- R15: fechamento das janelas / closing the windows ------------------------------------------

class Fechamento(Fluxo):
    PERGUNTAS = [("Estrutura do projeto", "nao")]

    def indice(self, tipo, **campos):
        eventos = self.c.eventos()
        for posicao, evento in enumerate(eventos):
            if evento["tipo"] == tipo and all(evento.get(k) == v for k, v in campos.items()):
                return posicao
        raise AssertionError(f"evento {tipo} {campos} não encontrado")

    def test_a_issue_termina_com_todas_as_janelas_fechadas(self):
        self.cenario(respostas=self.PERGUNTAS)
        self.assertEqual(self.c.roteador.rodar(), "concluida")
        self.assertTrue(self.c.adaptador.janelas)
        self.assertFalse(any(j["aberta"] for j in self.c.adaptador.janelas.values()))
        self.assertTrue(all(j["ident"] is None for j in self.c.roteador.dados["janelas"].values()))

    def test_os_executores_so_fecham_depois_que_a_conferencia_aprova(self):
        self.cenario(respostas=self.PERGUNTAS)
        self.c.roteador.rodar()
        aprovou = self.indice("entrega", no="conferencia", status="aprovado")
        fechamentos = [i for i, e in enumerate(self.c.eventos())
                       if e["tipo"] == "fechou" and e["agente"] in ("backend", "frontend")]
        self.assertEqual(len(fechamentos), 2)
        self.assertTrue(all(i > aprovou for i in fechamentos))

    def test_os_demais_fecham_quando_a_entrega_final_do_no_e_aceita(self):
        self.cenario(respostas=self.PERGUNTAS)
        self.c.roteador.rodar()
        for agente, etapa_seguinte in (("analista-spec", "contrato"), ("arquiteto", "tarefas"),
                                       ("code-reviewer", "seguranca")):
            self.assertLess(self.indice("fechou", agente=agente), self.indice("etapa", etapa=etapa_seguinte))

    def test_orquestrador_e_qa_so_fecham_no_fim_da_issue(self):
        self.cenario(respostas=self.PERGUNTAS)
        self.c.roteador.rodar()
        ultima = self.indice("etapa", etapa="commits")
        for agente in ("orquestrador", "qa"):
            self.assertGreater(self.indice("fechou", agente=agente), ultima)

    def test_executor_fechado_e_reaberto_numa_volta_da_revisao(self):
        self.cenario(
            roteiro={("revisao", "code-reviewer", None, 1): ok(status="reprovado", devolver_para=["T-003"])},
            respostas=self.PERGUNTAS,
        )
        self.c.roteador.rodar()
        self.assertEqual(len(self.aberturas("42-executor-frontend-T-003")), 2)
        self.assertIn(("executor", "frontend", "T-003", 2), self.c.adaptador.agentes)

    def test_um_pedido_nunca_fecha_o_pedinte(self):
        self.cenario(
            roteiro={("spec", "analista-spec", None, 1): pede("pesquisador")}, respostas=self.PERGUNTAS,
        )
        self.c.rodar_ate("contrato")
        fechados = [e["agente"] for e in self.c.eventos() if e["tipo"] == "fechou"]
        self.assertEqual(fechados.count("analista-spec"), 1)
        self.assertLess(self.indice("entrega", agente="analista-spec", rodada=2),
                        self.indice("fechou", agente="analista-spec"))

    def test_prazo_estourado_e_parar_nunca_fecha_nenhuma_janela(self):
        self.cenario(roteiro={("spec", "analista-spec", None, 1): silencio()}, respostas=[("Prazo", "parar")])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertNotIn("fechou", self.tipos())


# --- R16: documentação / documentation ---------------------------------------------------------

class Documentacao(Fluxo):
    def test_sim_abre_a_documentacao_de_projeto_e_segue_para_o_gate(self):
        self.cenario(respostas=[("Estrutura do projeto", "sim")])
        self.c.rodar_ate("gate")
        self.assertEqual(len(self.aberturas("42-documentacao-documentacao")), 1)
        titulo, linhas, opcoes = self.c.interface.perguntadas[0]
        self.assertEqual(list(opcoes), ["sim", "nao", "parar"])

    def test_nao_pula_a_documentacao_de_projeto(self):
        self.cenario(respostas=[("Estrutura do projeto", "nao")])
        self.c.rodar_ate("gate")
        self.assertEqual(self.aberturas("42-documentacao-documentacao"), [])

    def test_a_pergunta_vem_depois_das_docstrings(self):
        self.cenario(respostas=[("Estrutura do projeto", "nao")])
        self.c.rodar_ate("gate")
        self.assertIn(("docstrings", "docstrings", None, 1), self.c.adaptador.agentes)
        self.assertEqual(self.c.snapshots()[-2:], ["docstrings", "documentacao"])

    def test_parar_encerra_e_rodar_de_novo_pergunta_outra_vez(self):
        self.cenario(respostas=[("Estrutura do projeto", "parar"), ("Estrutura do projeto", "nao")])
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.roteador.etapa, "documentacao")
        self.c.roteador.liberar()
        self.c.rodar_ate("gate")
        self.assertInterfaceSemSobras()


# --- R17: Gate ------------------------------------------------------------------------------------

class Gate(Fluxo):
    SEM_DOC = ("Estrutura do projeto", "nao")

    def test_saida_zero_segue_para_os_commits(self):
        self.cenario(respostas=[self.SEM_DOC])
        self.c.rodar_ate("commits")
        self.assertEqual([i for i in self.c.git.log if i[0] == "gate"], [("gate",)])

    def test_saida_diferente_de_zero_mostra_a_saida_limpa_e_tres_opcoes(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "parar")])
        self.c.git.saidas_do_gate = [(1, "FAIL tests\x1b[31m vermelho\x1b]0;titulo\x07\nsegunda linha")]
        self.assertEqual(self.c.roteador.rodar(), "parada")
        titulo, linhas, opcoes = self.c.interface.perguntadas[-1]
        self.assertEqual(list(opcoes), ["rodar_de_novo", "devolver", "parar"])
        junto = "\n".join(linhas)
        self.assertIn("FAIL tests", junto)
        self.assertIn("segunda linha", junto)
        self.assertNotIn("\x1b", junto)
        self.assertNotIn("\x07", junto)

    def test_a_saida_muito_longa_e_cortada(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "parar")])
        self.c.git.saidas_do_gate = [(2, "\n".join(f"linha {n}" for n in range(500)))]
        self.c.roteador.rodar()
        linhas = self.c.interface.perguntadas[-1][1]
        self.assertLess(len(linhas), 40)
        self.assertIn("linha 499", "\n".join(linhas))

    def test_gate_falho_nao_segue_para_os_commits(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "parar")])
        self.c.git.saidas_do_gate = [(1, "falhou")]
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.roteador.etapa, "gate")
        self.assertNotIn("commits", self.c.snapshots())

    def test_rodar_de_novo_chama_o_gate_outra_vez(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "rodar_de_novo")])
        self.c.git.saidas_do_gate = [(1, "falhou"), (0, "ok")]
        self.c.rodar_ate("commits")
        self.assertEqual(len([i for i in self.c.git.log if i[0] == "gate"]), 2)
        self.assertInterfaceSemSobras()

    def test_devolver_tarefa_da_uma_volta_e_recomeca_pela_conferencia(self):
        self.cenario(respostas=[
            self.SEM_DOC, ("Gate falhou", "devolver"), ("Digite as tarefas", "T-002"), self.SEM_DOC,
        ])
        self.c.git.saidas_do_gate = [(1, "FAIL em T-002"), (0, "ok")]
        self.c.rodar_ate("commits")
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-002": 1})
        self.assertIn(("executor", "backend", "T-002", 2), self.c.adaptador.agentes)
        self.assertEqual(self.c.snapshots()[-9:], ["gate", "executores", "juncao", "conferencia", "revisao",
                                                   "seguranca", "docstrings", "documentacao", "gate"])
        self.assertEqual(len([i for i in self.c.git.log if i[0] == "gate"]), 2)
        relatorio = self.instrucao(self.c.git.raiz / "faixa-api", "executor-backend-T-002-r2")
        self.assertIn("gate-r1.md", relatorio)

    def test_o_relatorio_do_gate_leva_a_saida_limpa(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "devolver"), ("Digite as tarefas", "T-001"),
                                self.SEM_DOC])
        self.c.git.saidas_do_gate = [(1, "erro \x1b[31mvermelho\nem T-001"), (0, "ok")]
        self.c.rodar_ate("commits")
        texto = self.arquivo(self.c.git.worktree_da_issue(), ".orquestra/roteador/gate-r1.md")
        self.assertIn("em T-001", texto)
        self.assertNotIn("\x1b", texto)

    def test_tarefa_fora_do_plano_ou_texto_vazio_volta_ao_menu(self):
        self.cenario(respostas=[
            self.SEM_DOC,
            ("Gate falhou", "devolver"), ("Digite as tarefas", "T-999"),
            ("Gate falhou", "devolver"), ("Digite as tarefas", "   "),
            ("Gate falhou", "devolver"), ("Digite as tarefas", "T-001 T-001x"),
            ("Gate falhou", "parar"),
        ])
        self.c.git.saidas_do_gate = [(1, "falhou")]
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.roteador.dados["voltas"], {})
        self.assertEqual(len(self.c.interface.perguntadas), 5)

    def test_parar_encerra_e_rodar_de_novo_chama_o_gate_e_pergunta(self):
        self.cenario(respostas=[self.SEM_DOC, ("Gate falhou", "parar")])
        self.c.git.saidas_do_gate = [(1, "falhou"), (0, "ok")]
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.c.roteador.liberar()
        self.c.rodar_ate("commits")
        self.assertEqual(len([i for i in self.c.git.log if i[0] == "gate"]), 2)


# --- R18: commits ---------------------------------------------------------------------------------

class Commits(Fluxo):
    SEM_DOC = ("Estrutura do projeto", "nao")

    def blocos(self):
        return [bloco("test: testes do QA", "git add tests", "git commit -m test"),
                bloco("feat: T-001", "git add src/a.py", "git commit -m feat-a"),
                bloco("docs: documentacao", "git add docs", "git commit -m docs")]

    def test_digitar_executar_e_pular_cada_um_a_sua_maneira(self):
        self.cenario(respostas=[self.SEM_DOC] + [("Bloco de commit", r) for r in ("digitar", "executar", "pular")])
        blocos = self.blocos()
        self.c.git.blocos = blocos
        self.assertEqual(self.c.roteador.rodar(), "concluida")
        self.assertEqual([i for i in self.c.git.log if i[0] == "commit"], [("commit", blocos[1])])
        acoes = [e["acao"] for e in self.c.eventos() if e["tipo"] == "commit"]
        self.assertEqual(acoes, ["digitar", "executar", "pular"])
        self.assertInterfaceSemSobras()

    def test_cada_bloco_mostra_o_titulo_e_os_comandos_e_oferece_digitar_executar_pular_e_parar(self):
        self.cenario(respostas=[self.SEM_DOC] + [("Bloco de commit", "pular")] * 3)
        self.c.git.blocos = self.blocos()
        self.c.roteador.rodar()
        # [0] é a pergunta da documentação; [1] e [2] são o primeiro e o segundo bloco.
        # [0] is the documentation question; [1] and [2] are the first and second blocks.
        titulo, linhas, opcoes = self.c.interface.perguntadas[2]
        self.assertEqual(list(opcoes), ["digitar", "executar", "pular", "parar"])
        self.assertIn("2 de 3", titulo)
        self.assertIn("feat: T-001", "\n".join(linhas))
        self.assertIn("git commit -m feat-a", "\n".join(linhas))

    def test_sem_blocos_a_issue_termina(self):
        self.cenario(respostas=[self.SEM_DOC])
        self.assertEqual(self.c.roteador.rodar(), "concluida")
        self.assertEqual(self.c.roteador.etapa, "fim")

    def test_parar_no_meio_guarda_o_ponto_e_rodar_de_novo_continua_do_mesmo_bloco(self):
        self.cenario(respostas=[
            self.SEM_DOC, ("Bloco de commit", "executar"), ("Bloco de commit", "parar"),
            ("Bloco de commit", "executar"), ("Bloco de commit", "pular"),
        ])
        blocos = self.blocos()
        self.c.git.blocos = blocos
        self.assertEqual(self.c.roteador.rodar(), "parada")
        self.assertEqual(self.c.roteador.dados["bloco"], 1)
        self.assertEqual(self.c.roteador.rodar(), "concluida")
        self.assertEqual([i[1] for i in self.c.git.log if i[0] == "commit"], [blocos[0], blocos[1]])
        self.assertInterfaceSemSobras()

    def test_o_titulo_do_bloco_vem_do_git_e_aparece_limpo(self):
        self.cenario(respostas=[self.SEM_DOC, ("Bloco de commit", "parar")])
        self.c.git.blocos = [bloco("feat: x\x1b[31m vermelho", "git add \x1b]0;t\x07a")]
        self.c.roteador.rodar()
        junto = "\n".join(self.c.interface.perguntadas[-1][1])
        self.assertNotIn("\x1b", junto)
        self.assertNotIn("\x07", junto)


if __name__ == "__main__":
    unittest.main()
