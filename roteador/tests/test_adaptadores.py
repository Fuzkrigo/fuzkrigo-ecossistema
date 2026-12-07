"""Testes do comando da janela, comum aos dois adaptadores (briefing 2d-5a, seção 1.6).
Tests for the window command, shared by both adapters (briefing 2d-5a, section 1.6).

`command cd -- <pasta> && command exec <linha>`: o `command` ignora alias e função chamados `cd`
ou `exec` (o shell do Orca lê o ~/.bashrc; no bash, função com o nome de um builtin vence o
builtin), e o `exec` faz o processo da janela ser o próprio `ai-jail`.
`command cd -- <pasta> && command exec <linha>`: `command` ignores an alias or function named `cd`
or `exec` (Orca's shell reads ~/.bashrc; in bash, a function named like a builtin beats the
builtin), and `exec` makes the window process `ai-jail` itself.
"""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from maquina.tests.shell_sandbox import BASH
from roteador.adaptadores import AdaptadorErro, comando_da_janela


POSIX_COM_BASH = unittest.skipUnless(
    BASH and os.name == "posix",
    "o roteador roda no WSL; o bash do Windows devolve outros caminhos / the router runs on WSL; "
    "the Windows bash returns other paths",
)


class ComandoDaJanela(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()

    def test_o_comando_e_command_cd_e_command_exec(self):
        pasta = self.base / "a b"
        pasta.mkdir()
        self.assertEqual(
            comando_da_janela(pasta, "'/x/ai-jail' --no-save-config -- claude"),
            f"command cd -- {shlex.quote(pasta.as_posix())} && command exec '/x/ai-jail' --no-save-config -- claude",
        )

    def test_pasta_relativa_e_recusada(self):
        with self.assertRaises(AdaptadorErro):
            comando_da_janela(Path("relativa"), "x")

    def test_pasta_que_nao_existe_e_recusada(self):
        with self.assertRaises(AdaptadorErro):
            comando_da_janela(self.base / "nao-existe", "x")

    def test_arquivo_no_lugar_da_pasta_e_recusado(self):
        (self.base / "arquivo").write_text("x", encoding="utf-8")
        with self.assertRaises(AdaptadorErro):
            comando_da_janela(self.base / "arquivo", "x")

    @unittest.skipUnless(os.name == "posix", "nome com quebra de linha / name with a line break")
    def test_pasta_com_caractere_de_controle_e_recusada(self):
        pasta = self.base / "a\nb"
        pasta.mkdir()
        with self.assertRaises(AdaptadorErro):
            comando_da_janela(pasta, "x")

    def test_linha_vazia_ou_com_controle_e_recusada(self):
        for linha in ("", "a\nb", "a\x1bb", 5):
            with self.subTest(linha=linha):
                with self.assertRaises(AdaptadorErro):
                    comando_da_janela(self.base, linha)

    def test_a_mensagem_de_recusa_sai_limpa(self):
        with self.assertRaises(AdaptadorErro) as erro:
            comando_da_janela(self.base / "a\x1b[31mb", "x")
        self.assertNotIn("\x1b", str(erro.exception))

    @POSIX_COM_BASH
    def test_entra_na_pasta_mesmo_com_cd_redefinido_e_com_pasta_hostil(self):
        pasta = self.base / "pasta 'q' $(echo pwn) `x`"
        pasta.mkdir()
        comando = comando_da_janela(pasta, "pwd")
        for nome, preambulo in {
            "função": "cd() { echo pwn; }\n",
            "alias": "shopt -s expand_aliases\nalias cd='echo pwn'\n",
            "nenhum": "",
        }.items():
            with self.subTest(nome):
                processo = subprocess.run(
                    [BASH, "-c", preambulo + comando], cwd=self.base, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(processo.stdout.strip(), pasta.as_posix(), processo.stderr)
                self.assertNotIn("pwn\n", processo.stdout.replace(pasta.as_posix(), ""))

    @POSIX_COM_BASH
    def test_roda_o_programa_de_verdade_com_exec_e_cd_redefinidos(self):
        pasta = self.base / "pasta com espaco"
        pasta.mkdir()
        programa = (
            f"{shlex.quote(sys.executable)} -c "
            f"{shlex.quote('import os; print(os.getcwd())')}"
        )
        comando = comando_da_janela(pasta, programa)
        for nome, preambulo in {
            "exec função": "exec() { echo pwn; }\n",
            "exec alias": "shopt -s expand_aliases\nalias exec='echo pwn'\n",
            "exec e cd funções": "exec() { echo pwn; }\ncd() { echo pwn; }\n",
        }.items():
            with self.subTest(nome):
                processo = subprocess.run(
                    [BASH, "-c", preambulo + comando], cwd=self.base, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(processo.stdout.strip(), pasta.as_posix(), processo.stderr)



class ContratoDoAdaptador(unittest.TestCase):
    """Todo adaptador tem cada método do protocolo `Adaptador` (2d-5b: `causa_da_saida` entrou nele,
    e não como método opcional, para um nome errado não passar calado).
    Every adapter has each method of the `Adaptador` protocol (2d-5b: `causa_da_saida` joined it,
    not as an optional method, so a wrong name does not pass silently)."""

    def test_o_protocolo_tem_os_seis_metodos(self):
        from roteador.interfaces import Adaptador
        metodos = {nome for nome in vars(Adaptador) if not nome.startswith("_")}
        self.assertEqual(metodos, {"abrir", "pronto", "digitar", "vivo", "fechar", "causa_da_saida"})

    def test_cada_adaptador_implementa_todo_o_protocolo(self):
        from roteador.adaptadores.orca import AdaptadorOrca
        from roteador.adaptadores.tmux import AdaptadorTmux
        from roteador.interfaces import Adaptador
        from roteador.tests.falsos import AdaptadorFalso
        metodos = [nome for nome in vars(Adaptador) if not nome.startswith("_")]
        for classe in (AdaptadorTmux, AdaptadorOrca, AdaptadorFalso):
            for nome in metodos:
                with self.subTest(classe=classe.__name__, metodo=nome):
                    self.assertTrue(callable(getattr(classe, nome, None)))

if __name__ == "__main__":
    unittest.main()
