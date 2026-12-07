"""Testes do comando de linha (briefing 2d-2, seção 1.6).
Tests for the command-line tool (briefing 2d-2, section 1.6).

python3 -m roteador.linha mostra a linha de shell de um agente; serve à medição
da Parte 3 e a estes testes.
python3 -m roteador.linha shows an agent's shell line; it serves the Part 3
measurement and these tests.
"""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from roteador import catalogo, executaveis, linha, papel, perfis
from roteador.tests.apoio import RAIZ

PROMPT = "Sessao de medicao do roteador. Responda apenas OK."
AI_JAIL = Path("/opt/ai jail/ai-jail")
INICIO = "'/opt/ai jail/ai-jail' --no-save-config -- "


class ComandoDeLinha(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name).resolve()
        self.textos = self.pasta / "estado" / "medicao"
        self.agentes_agy = self.pasta / "gemini" / "agents"
        ambiente = {"HOME": self.pasta.as_posix(), "USERPROFILE": str(self.pasta)}
        patcher = mock.patch.dict(os.environ, ambiente)
        patcher.start()
        self.addCleanup(patcher.stop)
        resolvedor = mock.patch.object(executaveis, "resolver", return_value=AI_JAIL)
        self.resolvedor = resolvedor.start()
        self.addCleanup(resolvedor.stop)

    def roda(self, *args):
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = linha.main(list(args))
        return codigo, saida.getvalue(), erro.getvalue()

    def comum(self, chave, *extra):
        return self.roda(
            chave, "--issue", "0", "--no", "revisao", "--rodada", "1",
            "--pasta-textos", self.textos.as_posix(), *extra,
        )

    def test_claude_imprime_uma_linha_e_grava_o_texto(self):
        codigo, saida, erro = self.comum("code-reviewer")
        self.assertEqual((codigo, erro), (0, ""))
        self.assertTrue(saida.endswith("\n"))
        self.assertEqual(saida.count("\n"), 1)
        self.assertTrue(saida.startswith(INICIO + "claude "))
        self.assertIn(f"'{PROMPT}'", saida)
        self.assertIsNotNone(re.search(
            r"--session-id [0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12} ", saida))
        (arquivo,) = self.textos.iterdir()
        agente = catalogo.carregar(RAIZ)["code-reviewer"]
        self.assertEqual(arquivo.read_text(encoding="utf-8"), papel.texto_do_papel(agente, RAIZ))
        self.assertIn(arquivo.as_posix(), saida)

    def test_resolve_o_ai_jail_pelo_executaveis_com_a_home(self):
        self.comum("qa")
        self.resolvedor.assert_called_once()
        self.assertEqual(self.resolvedor.call_args.args[:2], ("ai-jail", Path.home()))

    def test_ai_jail_recusado_e_falha_com_a_mensagem_no_stderr(self):
        self.resolvedor.side_effect = executaveis.ExecutavelRecusado("ai-jail: não achei")
        codigo, saida, erro = self.comum("qa")
        self.assertEqual((codigo, saida), (1, ""))
        self.assertIn("ai-jail", erro)

    def test_cada_chamada_gera_uma_sessao_nova(self):
        sessoes = {re.search(r"--session-id (\S+)", self.comum("qa")[1]).group(1) for _ in range(3)}
        self.assertEqual(len(sessoes), 3)

    def test_codex_grava_a_string_toml(self):
        codigo, saida, _ = self.comum("backend", "--tarefa", "T-001")
        self.assertEqual(codigo, 0)
        self.assertEqual(saida.count("\n"), 1)
        self.assertTrue(saida.startswith(INICIO + "codex "))
        (arquivo,) = self.textos.iterdir()
        conteudo = arquivo.read_text(encoding="utf-8")
        self.assertTrue(conteudo.startswith('"') and conteudo.endswith('"'))
        self.assertIn("Sua faixa: backend", conteudo)

    def test_antigravity_sem_pasta_de_agentes_nao_grava_nada(self):
        codigo, saida, _ = self.comum("docstrings")
        self.assertEqual(codigo, 0)
        self.assertIn("--agent fuzkrigo-docstrings", saida)
        self.assertFalse(self.textos.exists())
        self.assertFalse(self.agentes_agy.exists())
        self.assertEqual([p.name for p in self.pasta.iterdir()], [])

    def test_antigravity_com_pasta_de_agentes_grava_o_agent_md(self):
        codigo, saida, _ = self.comum("docstrings", "--pasta-agentes-agy", self.agentes_agy.as_posix())
        self.assertEqual((codigo, saida.count("\n")), (0, 1))
        arquivo = self.agentes_agy / "fuzkrigo-docstrings" / "agent.md"
        agente = catalogo.carregar(RAIZ)["docstrings"]
        self.assertEqual(arquivo.read_text(encoding="utf-8"),
                         perfis.arquivo_de_agente_agy(agente, RAIZ))

    def test_argumentos_invalidos_saem_com_2_e_mensagem_no_stderr(self):
        base = ["--issue", "0", "--no", "revisao", "--rodada", "1", "--pasta-textos", self.textos.as_posix()]
        casos = {
            "agente desconhecido": ["nao-existe", *base],
            "issue com ponto e vírgula": ["qa", "--issue", "a;b", *base[2:]],
            "tarefa errada": ["qa", *base, "--tarefa", "T-1"],
            "rodada zero": ["qa", "--issue", "0", "--no", "revisao", "--rodada", "0",
                            "--pasta-textos", self.textos.as_posix()],
            "rodada não numérica": ["qa", "--issue", "0", "--no", "revisao", "--rodada", "x",
                                    "--pasta-textos", self.textos.as_posix()],
            "pasta de textos relativa": ["qa", "--issue", "0", "--no", "revisao", "--rodada", "1",
                                         "--pasta-textos", "relativa"],
            "falta argumento": ["qa"],
            "sem argumento nenhum": [],
        }
        for nome, args in casos.items():
            with self.subTest(nome):
                codigo, saida, erro = self.roda(*args)
                self.assertEqual(codigo, 2, erro)
                self.assertEqual(saida, "")
                self.assertTrue(erro.strip())
        self.assertFalse(self.textos.exists())

    def test_mensagem_de_agente_desconhecido_diz_a_chave(self):
        _, _, erro = self.comum("nao-existe")
        self.assertIn("nao-existe", erro)

    @unittest.skipUnless(os.name == "posix", "modo POSIX / POSIX mode")
    def test_python_dash_m_roteador_linha(self):
        """Sem o mock: o ai-jail é achado no PATH e conferido de verdade.
        Without the mock: ai-jail is found on PATH and really checked."""
        pasta_bin = self.pasta / "bin"
        pasta_bin.mkdir()
        falso = pasta_bin / "ai-jail"
        falso.write_text("#!/bin/sh\n", encoding="utf-8")
        falso.chmod(0o755)
        ambiente = dict(os.environ, HOME=self.pasta.as_posix(), USERPROFILE=str(self.pasta),
                        PATH=pasta_bin.as_posix() + os.pathsep + os.environ["PATH"])
        comando = [sys.executable, "-m", "roteador.linha", "qa", "--issue", "0", "--no", "revisao",
                   "--rodada", "1", "--pasta-textos", self.textos.as_posix()]
        ok = subprocess.run(comando, cwd=RAIZ, env=ambiente, capture_output=True, text=True,
                            encoding="utf-8", check=False)
        self.assertEqual((ok.returncode, ok.stderr), (0, ""))
        self.assertEqual(ok.stdout.count("\n"), 1)
        self.assertTrue(ok.stdout.startswith(f"{falso.as_posix()} --no-save-config -- claude "))
        ruim = subprocess.run(comando[:3] + ["x;y"] + comando[4:], cwd=RAIZ, env=ambiente,
                              capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(ruim.returncode, 2)
        sem_programa = subprocess.run(comando, cwd=RAIZ, env=dict(ambiente, PATH=os.devnull),
                                      capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(sem_programa.returncode, 1)
        self.assertIn("ai-jail", sem_programa.stderr)


if __name__ == "__main__":
    unittest.main()
