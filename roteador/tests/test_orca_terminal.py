"""Testes do adaptador Orca, parte 2: abrir, pronto, digitar, vivo, causa da saída e fechar (briefing
2d-5b, seção 1.8 e "Sonda complementar"). Com a CLI falsa de `apoio_orca.py`; uma classe a roda como
processo (`[sys.executable, script]`), para provar o `subprocess.run` com o código de saída 1 da CLI.
Tests for the Orca adapter, part 2: open, ready, type, alive, exit cause and close (briefing 2d-5b).
With the fake CLI from `apoio_orca.py`; one class runs it as a process, to prove `subprocess.run`
with the CLI's exit code 1.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from roteador.adaptadores import AdaptadorErro, comando_da_janela
from roteador.adaptadores.orca import AdaptadorOrca
from roteador.tests.apoio_orca import (
    LINHA, ORCA, PROMPT_BLOQUEADO, SCRIPT_DA_CLI, TITULO, BaseOrca as Base, OrcaFalsa, envelope,
    erro_da_cli, erro_de_prazo,
)


class Abrir(Base):
    def test_abrir_cria_o_terminal_com_o_comando_da_janela_e_devolve_orca_handle(self):
        ident = self.abrir()
        self.assertEqual(ident, "orca:term_00000001-aaaa-bbbb-cccc-dddddddddddd")
        self.assertEqual(self.cli.comandos()[3], [
            "terminal", "create", "--worktree", f"id:repo-ficticio-1::{self.pasta}", "--title", TITULO,
            "--command", comando_da_janela(self.pasta, LINHA), "--json",
        ])

    def test_handle_fora_do_padrao_e_erro(self):  # mutação 33
        for handle in ("x", "term_", "term_a b", "term_" + "a" * 65, "term_a;rm -rf", "--json",
                       "term_a\n", 123, None):
            with self.subTest(handle=repr(handle)[:20]):
                self.responder("terminal create", (0, envelope({"terminal": {"handle": handle}}), ""))
                with self.assertRaises(AdaptadorErro):
                    self.abrir()

    def test_create_com_erro_ou_sem_terminal_e_erro(self):
        for resposta in ((1, erro_da_cli("create_failed"), ""), (0, envelope({}), ""),
                         (0, envelope({"terminal": "term_1"}), "")):
            with self.subTest(resposta=resposta[1]):
                self.responder("terminal create", resposta)
                with self.assertRaises(AdaptadorErro):
                    self.abrir()

    def test_titulo_pasta_ou_linha_invalidos_sao_recusados_sem_chamar_a_cli(self):
        casos = (("a b", self.pasta, LINHA), ("-x", self.pasta, LINHA), (TITULO, Path("relativa"), LINHA),
                 (TITULO, self.base / "nao-existe", LINHA), (TITULO, self.pasta, "a\nb"),
                 (TITULO, self.pasta, ""))
        for titulo, pasta, linha in casos:
            with self.subTest(titulo=titulo, pasta=str(pasta), linha=linha):
                with self.assertRaises(AdaptadorErro):
                    self.adaptador.abrir(titulo, pasta, linha)
        self.assertEqual(self.cli.chamadas, [])


class Pronto(Base):
    def wait(self, **campos):
        corpo = {"handle": "term_1", "condition": "tui-idle", "satisfied": True, "status": "running",
                 "exitCode": None, **campos}
        self.responder("terminal wait", (0, envelope({"wait": corpo}), ""))
        return self.adaptador.pronto("orca:term_1", 5)

    def test_o_argv_do_wait(self):
        ident = self.abrir()
        self.assertIs(self.adaptador.pronto(ident, 5), True)
        self.assertEqual(self.cli.comandos()[-1], [
            "terminal", "wait", "--terminal", self.handle(ident), "--for", "tui-idle", "--timeout-ms", "5000",
            "--json",
        ])

    def test_so_e_pronto_com_satisfied_e_running(self):
        self.assertIs(self.wait(), True)
        self.assertIs(self.wait(satisfied=False), False)
        self.assertIs(self.wait(status="exited"), False)

    def test_campos_de_tipo_errado_sao_erro(self):
        for campos in ({"satisfied": "true"}, {"satisfied": 1}, {"status": None}):
            with self.subTest(campos=campos), self.assertRaises(AdaptadorErro):
                self.wait(**campos)

    def test_prazo_esgotado_e_falso_e_nao_erro(self):
        """O `wait` sem `tui-idle` no prazo sai com código 1 e `error.code` "timeout" (sonda complementar, item 7).
        `wait` without `tui-idle` in time exits with code 1 and `error.code` "timeout"."""
        ident = self.abrir()
        self.cli.esperas_esgotadas.add(self.handle(ident))
        self.assertIs(self.adaptador.pronto(ident, 2), False)
        self.responder("terminal wait", (1, erro_de_prazo(), ""))
        self.assertIs(self.adaptador.pronto("orca:term_1", 2), False)

    def test_ok_que_nao_e_false_com_timeout_e_erro_e_nao_falso(self):  # mutação 41
        """`ok: 0` ou `ok: null` não é `ok: false`: o `error.code` "timeout" ao lado deles não vale.
        `ok: 0` or `ok: null` is not `ok: false`: the `error.code` "timeout" beside them does not count."""
        for ok_estranho in (0, None, "", []):
            with self.subTest(ok=ok_estranho):
                resposta = {"ok": ok_estranho, "error": {"code": "timeout", "message": "timeout"}}
                self.responder("terminal wait", (1, resposta, ""))
                with self.assertRaises(AdaptadorErro) as contexto:
                    self.adaptador.pronto("orca:term_1", 5)
                self.assertIn("campo ok fora do formato", str(contexto.exception))

    def test_handle_velho_e_falso_e_outro_erro_sobe(self):
        self.assertIs(self.adaptador.pronto("orca:term_nao-existe", 5), False)
        self.responder("terminal wait", (1, erro_da_cli("outro_codigo"), ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.pronto("orca:term_1", 5)


class Digitar(Base):
    def send(self, codigo=0, resposta=None):
        self.responder("terminal send", (codigo, resposta, ""))
        return self.adaptador.digitar("orca:term_1", "Leia a instrução.")

    def test_o_argv_do_send_tem_o_texto_e_o_enter_juntos(self):
        ident = self.abrir()
        linha = "Leia .orquestra/x.md e siga; $(echo pwn) 'aspas' Enter C-c ação"
        self.assertIs(self.adaptador.digitar(ident, linha), True)
        self.assertEqual(self.cli.comandos()[-1], [
            "terminal", "send", "--terminal", self.handle(ident), "--text", linha, "--enter", "--json",
        ])

    def test_agent_prompt_blocked_devolve_false(self):  # mutação 14
        self.assertIs(self.send(1, erro_da_cli(PROMPT_BLOQUEADO, effectsApplied=False)), False)

    def test_ok_que_nao_e_false_com_agent_prompt_blocked_e_erro_e_nao_false(self):  # mutação 41
        for ok_estranho in (0, None, "", []):
            with self.subTest(ok=ok_estranho):
                resposta = {"ok": ok_estranho, "error": {"code": PROMPT_BLOQUEADO, "message": PROMPT_BLOQUEADO}}
                with self.assertRaises(AdaptadorErro) as contexto:
                    self.send(1, resposta)
                self.assertIn("campo ok fora do formato", str(contexto.exception))

    def test_handle_velho_devolve_false(self):
        self.assertIs(self.adaptador.digitar("orca:term_nao-existe", "Leia a instrução."), False)

    def test_outro_codigo_de_erro_sobe(self):
        with self.assertRaises(AdaptadorErro):
            self.send(1, erro_da_cli("outro_codigo"))

    def test_accepted_falso_devolve_false(self):
        self.assertIs(self.send(0, envelope({"send": {"handle": "term_1", "accepted": False}})), False)

    def test_accepted_que_nao_e_booleano_e_erro(self):  # mutação 30
        for valor in ("false", "true", 1, None):
            with self.subTest(valor=valor), self.assertRaises(AdaptadorErro):
                self.send(0, envelope({"send": {"handle": "term_1", "accepted": valor}}))
        with self.assertRaises(AdaptadorErro):
            self.send(0, envelope({"send": {"handle": "term_1"}}))
        with self.assertRaises(AdaptadorErro):
            self.send(0, envelope({}))

    def test_linha_vazia_longa_com_controle_ou_que_parece_opcao_e_recusada_sem_chamar(self):
        for linha in ("", "a" * 501, "a\nb", "a\rb", "a\tb", "a\x1b[2Jb", "-x", "--enter", None):
            with self.subTest(linha=repr(linha)[:20]), self.assertRaises(AdaptadorErro):
                self.adaptador.digitar("orca:term_1", linha)
        self.assertEqual(self.cli.chamadas, [])


class Vivo(Base):
    def show(self, **campos):
        corpo = {"handle": "term_1", "connected": True, "writable": True, "preview": "tela", **campos}
        self.responder("terminal show", (0, envelope({"terminal": corpo}), ""))
        return self.adaptador.vivo("orca:term_1")

    def test_vivo_so_com_connected_e_sem_exitcause(self):
        self.assertIs(self.show(), True)
        self.assertIs(self.show(exitCause=None), True)
        self.assertIs(self.show(connected=False), False)

    def test_exitcause_e_morto_mesmo_com_connected(self):  # mutação 21
        for causa in ({"kind": "exited", "exitCode": 0}, {"kind": "operator_close"}, {"kind": "outro"}, "x"):
            with self.subTest(causa=causa):
                self.assertIs(self.show(exitCause=causa), False)

    def test_handle_velho_e_morto_e_outro_erro_sobe(self):
        self.assertIs(self.adaptador.vivo("orca:term_nao-existe"), False)
        self.responder("terminal show", (1, erro_da_cli("outro_codigo"), ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.vivo("orca:term_1")

    def test_connected_que_nao_e_booleano_e_erro(self):
        for valor in ("true", 1, None):
            with self.subTest(valor=valor), self.assertRaises(AdaptadorErro):
                self.show(connected=valor)

    def test_ciclo_completo_com_a_cli_falsa(self):
        ident = self.abrir()
        self.assertIs(self.adaptador.vivo(ident), True)
        self.adaptador.fechar(ident)
        self.assertIs(self.adaptador.vivo(ident), False)
        self.assertEqual(self.adaptador.causa_da_saida(ident), "operator_close")


class CausaDaSaida(Base):
    def causa(self, **campos):
        corpo = {"handle": "term_1", "connected": False, "preview": "tela", **campos}
        self.responder("terminal show", (0, envelope({"terminal": corpo}), ""))
        return self.adaptador.causa_da_saida("orca:term_1")

    def test_so_exited_e_operator_close_passam(self):
        self.assertEqual(self.causa(exitCause={"kind": "exited", "exitCode": 3}), "exited")
        self.assertEqual(self.causa(exitCause={"kind": "operator_close"}), "operator_close")

    def test_outro_valor_vira_desconhecido(self):
        for causa in ({"kind": "crashed"}, {"kind": "exited\x1b[2J"}, {"kind": 1}, {}, "exited", None):
            with self.subTest(causa=causa):
                self.assertEqual(self.causa(exitCause=causa), "desconhecido")
        self.assertEqual(self.causa(), "desconhecido")

    def test_handle_velho_e_desconhecido(self):
        self.assertEqual(self.adaptador.causa_da_saida("orca:term_nao-existe"), "desconhecido")


class Fechar(Base):
    def test_fechar_usa_close_com_tab(self):
        ident = self.abrir()
        self.adaptador.fechar(ident)
        self.assertEqual(self.cli.comandos()[-1],
                         ["terminal", "close", "--terminal", self.handle(ident), "--tab", "--json"])

    def test_fechar_duas_vezes_ou_handle_velho_nao_e_erro(self):
        ident = self.abrir()
        self.adaptador.fechar(ident)
        self.adaptador.fechar(ident)
        self.adaptador.fechar("orca:term_nao-existe")

    def test_ptykilled_nao_e_usado(self):
        self.responder("terminal close", (0, envelope({"close": {"handle": "term_1", "ptyKilled": False}}), ""))
        self.assertIsNone(self.adaptador.fechar("orca:term_1"))

    def test_outro_erro_ao_fechar_sobe(self):
        self.responder("terminal close", (1, erro_da_cli("outro_codigo"), ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.fechar("orca:term_1")


class Identificador(Base):
    def test_identificador_fora_do_formato_e_recusado_antes_de_chamar_a_cli(self):
        operacoes = (
            lambda ident: self.adaptador.pronto(ident, 5), lambda ident: self.adaptador.digitar(ident, "x"),
            self.adaptador.vivo, self.adaptador.fechar, self.adaptador.causa_da_saida,
        )
        for ident in ("tmux:%1", "orca:x", "orca:term_a b", "term_1", "orca:term_1\n", None, 7):
            for operacao in operacoes:
                with self.subTest(ident=ident), self.assertRaises(AdaptadorErro):
                    operacao(ident)
        self.assertEqual(self.cli.chamadas, [])


class ComProcessoDeVerdade(unittest.TestCase):
    """A CLI falsa como processo: o `subprocess.run` de verdade, com o código de saída 1 da CLI.
    The fake CLI as a process: the real `subprocess.run`, with the CLI's exit code 1."""

    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        script = Path(temporaria.name) / "orca_falsa.py"
        script.write_text(SCRIPT_DA_CLI, encoding="utf-8")

        def executar(argv, **opcoes):
            return subprocess.run([sys.executable, str(script), *argv[1:]], **opcoes)

        self.adaptador = AdaptadorOrca(ORCA, executar=executar)

    def test_vivo_com_processo_de_verdade(self):
        self.assertIs(self.adaptador.vivo("orca:term_1"), True)

    def test_handle_velho_com_codigo_1_e_morto_e_ja_fechado(self):
        self.assertIs(self.adaptador.vivo("orca:term_velho-1"), False)
        self.assertIsNone(self.adaptador.fechar("orca:term_velho-1"))
        self.assertIsNone(self.adaptador.fechar("orca:term_2"))


class ExecutarPadrao(unittest.TestCase):
    def test_o_executar_padrao_e_o_subprocess_run(self):
        adaptador = AdaptadorOrca(ORCA)
        self.assertIs(adaptador._executar, subprocess.run)

    def test_o_programa_e_guardado_como_texto(self):
        self.assertEqual(AdaptadorOrca(ORCA, executar=OrcaFalsa())._orca, str(ORCA))


if __name__ == "__main__":
    unittest.main()
