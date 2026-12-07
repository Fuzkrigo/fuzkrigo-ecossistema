"""Testes do terminal do roteador e do lançador (briefing 2d-4, seção 1.5).
Tests for the router terminal and the launcher (briefing 2d-4, section 1.5).
"""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from roteador import catalogo, lancador, mensagens, perfis
from roteador.terminal import Terminal
from roteador.tests.apoio import RAIZ

AGENTES = catalogo.carregar(RAIZ)
AI_JAIL = Path("/opt/ai jail/ai-jail")
INICIO = "'/opt/ai jail/ai-jail' --no-save-config -- "


class Roteiro:
    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.saida = []

    def entrada(self, _pergunta):
        return self.respostas.pop(0)

    def mostrar(self, texto):
        self.saida.append(texto)


class TerminalDoRoteador(unittest.TestCase):
    def terminal(self, *respostas):
        roteiro = Roteiro(*respostas)
        return Terminal(entrada=roteiro.entrada, saida=roteiro.mostrar), roteiro

    def test_mostrar_limpa_texto_de_agente(self):
        terminal, roteiro = self.terminal()
        terminal.mostrar("feito\x1b]0;titulo\x07\x1b[2J\nlinha falsa")
        self.assertEqual(roteiro.saida, ["feitolinha falsa"])

    def test_perguntar_numera_as_opcoes_e_devolve_a_chave(self):
        terminal, roteiro = self.terminal("2")
        resposta = terminal.perguntar("Prazo", ["T-001 estourou"], {"esperar": "Esperar mais", "parar": "Parar"})
        self.assertEqual(resposta, "parar")
        self.assertIn("  1) Esperar mais", roteiro.saida)
        self.assertIn("  2) Parar", roteiro.saida)
        self.assertIn("== Prazo ==", roteiro.saida)

    def test_perguntar_limpa_as_linhas_do_agente(self):
        terminal, roteiro = self.terminal("1")
        terminal.perguntar("x", ["resumo\x1b[31m falso\n"], {"a": "A"})
        self.assertIn("resumo falso", roteiro.saida)
        self.assertFalse(any("\x1b" in linha for linha in roteiro.saida))

    def test_resposta_invalida_pergunta_de_novo(self):
        terminal, roteiro = self.terminal("0", "9", "abc", "", " 1 ")
        self.assertEqual(terminal.perguntar("x", [], {"a": "A", "b": "B"}), "a")
        self.assertEqual(sum("inválida" in linha for linha in roteiro.saida), 4)

    def test_pedir_texto_devolve_o_que_foi_digitado(self):
        terminal, roteiro = self.terminal("minha resposta")
        self.assertEqual(terminal.pedir_texto("Responda"), "minha resposta")
        self.assertIn("Responda", roteiro.saida)

    def test_usa_input_e_print_por_padrao(self):
        terminal = Terminal()
        self.assertIs(terminal._entrada, input)
        self.assertIs(terminal._saida, print)


class Lancador(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self._pasta.cleanup)
        self.textos = Path(self._pasta.name).resolve() / "textos"
        self.home = Path(self._pasta.name).resolve() / "home"
        self.pasta = Path(self._pasta.name).resolve() / "worktree"
        self.home.mkdir()

    def abrir(self, chave, no, tarefa=None):
        r = mensagens.Rodada("42", no, chave, tarefa, 1)
        return lancador.abertura(
            AGENTES[chave], r, mensagens.prompt_inicial(r), self.home, self.textos, RAIZ,
            AI_JAIL, self.pasta, gerar_sessao=lambda: "12345678-1234-1234-1234-123456789abc",
        ), r

    def test_claude_ganha_id_de_sessao_e_texto_do_papel(self):
        (linha, sessao, _), r = self.abrir("orquestrador", "tarefas")
        self.assertEqual(sessao, "12345678-1234-1234-1234-123456789abc")
        self.assertTrue(linha.startswith(INICIO + "claude "))
        self.assertIn(mensagens.prompt_inicial(r), linha)
        self.assertEqual(len(list(self.textos.iterdir())), 1)

    def test_codex_fica_sem_id_de_sessao(self):
        (linha, sessao, _), _ = self.abrir("backend", "executor", "T-001")
        self.assertIsNone(sessao)
        self.assertTrue(linha.startswith(INICIO + "codex "))

    def test_antigravity_nao_grava_texto_de_papel(self):
        (linha, sessao, _), _ = self.abrir("docstrings", "docstrings")
        self.assertIsNone(sessao)
        self.assertIn("agy", linha)
        self.assertFalse(self.textos.exists())

    def test_a_linha_leva_worktree_so_quando_a_pasta_e_worktree_ligada(self):
        for ligada in (True, False):
            with self.subTest(ligada=ligada):
                with mock.patch.object(lancador, "e_worktree_ligada", return_value=ligada) as conferencia:
                    (linha, _, _), _ = self.abrir("backend", "executor", "T-001")
                conferencia.assert_called_once_with(self.pasta)
                self.assertEqual("--worktree" in linha.split(" -- ")[0].split(), ligada)

    def test_a_linha_chama_o_ai_jail_direto_e_nunca_grava_perfil(self):
        (linha, _, _), _ = self.abrir("qa", "testes-aceite")
        self.assertTrue(linha.startswith(INICIO))
        self.assertNotIn("_jail", linha)

    def test_a_linha_e_uma_linha_so(self):
        (linha, _, _), _ = self.abrir("qa", "testes-aceite")
        self.assertNotIn("\n", linha)

    def test_sessao_padrao_e_um_uuid4_diferente_a_cada_abertura(self):
        r = mensagens.Rodada("42", "tarefas", "orquestrador", None, 1)
        argumentos = (AGENTES["orquestrador"], r, mensagens.prompt_inicial(r), self.home, self.textos,
                      RAIZ, AI_JAIL, self.pasta)
        self.assertNotEqual(lancador.abertura(*argumentos)[1], lancador.abertura(*argumentos)[1])

    def test_antigravity_grava_o_agent_md_na_home_e_devolve_o_sha256(self):
        (_, sessao, sha), _ = self.abrir("docstrings", "docstrings")
        arquivo = self.home.joinpath(*perfis.partes_do_agente_agy(AGENTES["docstrings"]))
        self.assertEqual(arquivo.read_text(encoding="utf-8"),
                         perfis.arquivo_de_agente_agy(AGENTES["docstrings"], RAIZ))
        self.assertEqual(sha, hashlib.sha256(arquivo.read_bytes()).hexdigest())
        self.assertIsNone(sessao)

    def test_claude_e_codex_nao_tem_sha_de_agent_md(self):
        for chave, no, tarefa in (("orquestrador", "tarefas", None), ("backend", "executor", "T-001")):
            with self.subTest(chave=chave):
                (_, _, sha), _ = self.abrir(chave, no, tarefa)
                self.assertIsNone(sha)
        self.assertFalse((self.home / ".gemini").exists())


if __name__ == "__main__":
    unittest.main()
