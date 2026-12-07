"""Prova da linha de shell, num bash limpo (briefing 2d-5a, seção 1.3).
Shell-line proof, in a clean bash (briefing 2d-5a, section 1.3).

A linha chama o `ai-jail` direto, sem a função `_jail` do `~/.bashrc` (o shell que o tmux abre
não lê o `~/.bashrc`; o do Orca lê, e alias e função dele não podem interferir). O ai-jail é
falso: grava os argumentos recebidos separados por NUL, e o que ele recebe é comparado com o
argv esperado, com o texto do papel recuperado inteiro.
The line calls `ai-jail` directly, without the `_jail` function from `~/.bashrc` (the shell tmux
opens does not read `~/.bashrc`; Orca's does, and its aliases and functions must not interfere).
ai-jail is a fake: it prints the arguments it received separated by NUL, and what it receives is
compared with the expected argv, with the role text recovered whole.
"""
import json
import os
import re
import shlex
import subprocess
import tempfile
import tomllib
import unittest
import uuid
from pathlib import Path

from maquina.tests.shell_sandbox import BASH, as_text
from roteador import catalogo, perfis
from roteador.tests.apoio import RAIZ

AGENTES = catalogo.carregar(RAIZ)

# Fake que imprime cada argumento seguido de NUL; só builtins do sh.
# Fake that prints each argument followed by NUL; sh builtins only.
FAKE_AI_JAIL_NUL = "#!/bin/sh\nprintf '%s\\0' \"$@\"\n"

# O texto do papel do teste: tudo que um shell poderia interpretar.
# The test's role text: everything a shell could interpret.
TEXTO_HOSTIL = "\n".join([
    "--começa com traço",
    "aspas 'simples' e \"duplas\", $HOME, ${HOME}, `id`, $(echo pwn), $((1+1))",
    "barra \\ invertida, \\n literal, \\\\ dupla, \\$HOME",
    "tab\taqui, sino \x07, esc \x1b[0m, emoji \U0001F600, acento ação",
    "curinga * ? [a-z], til ~, bang !!, ponto e vírgula ; rm -rf /, pipe | e & e > /tmp/x",
    "'\"$(cat /etc/passwd)\"'",
    "heredoc <<EOF e EOF",
    "fim",
])


@unittest.skipUnless(BASH, "bash não está no PATH / bash is not on PATH")
class ProvaDaLinhaDeShell(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.root = Path(pasta.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        # Caminho do ai-jail hostil: espaço, aspas, cifrão, crase e parênteses.
        # Hostile ai-jail path: space, quotes, dollar sign, backtick and parentheses.
        pasta_do_programa = self.root / "bin dir 'q' $(echo pwn) `x`"
        pasta_do_programa.mkdir()
        self.ai_jail = pasta_do_programa / "ai-jail"
        self.ai_jail.write_text(FAKE_AI_JAIL_NUL, encoding="utf-8", newline="\n")
        self.ai_jail.chmod(0o755)
        # Pasta hostil: espaço, aspas, cifrão, crase e parênteses.
        # Hostile folder: space, quotes, dollar sign, backtick and parentheses.
        self.pasta_textos = self.root / "textos $(echo pwn) 'q' `x`"

    def bash_limpo(self, linha, bashrc=None):
        """`bash -c` sem carregar o agentes.bash; `bashrc` simula um ambiente que o Orca carrega.
        `bash -c` without loading agentes.bash; `bashrc` simulates an environment Orca loads."""
        env = {"PATH": os.environ.get("PATH", ""), "HOME": self.home.as_posix()}
        script = (bashrc + "\n" if bashrc else "") + linha
        return subprocess.run([BASH, "-c", script], env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)

    def contexto(self, agente):
        return perfis.Contexto(
            issue="42", no="revisao", tarefa=None, rodada=1,
            id_sessao=str(uuid.uuid4()) if agente.cli == "claude" else None,
            prompt_inicial="Sessao de medicao: leia 'x' e $(responda) OK.",
            home=self.home, pasta_textos=self.pasta_textos,
        )

    def roda(self, chave, worktree=False, bashrc=None):
        """Devolve (argumentos recebidos pelo ai-jail, argv esperado, textos, linha).
        Returns (arguments ai-jail received, expected argv, texts, line)."""
        agente = AGENTES[chave]
        contexto = self.contexto(agente)
        argv = perfis.montar_argv(agente, contexto)
        textos = perfis.gravar_texto_do_papel(agente, contexto, TEXTO_HOSTIL)
        linha = perfis.linha_de_shell(argv, textos, self.ai_jail, worktree)
        processo = self.bash_limpo(linha, bashrc)
        saida = as_text(processo.stdout)
        self.assertEqual(processo.returncode, 0, saida)
        recebido = saida.split("\0")[:-1]
        esperado = ["--no-save-config", *(["--worktree"] if worktree else []), "--"]
        for item in argv:
            if perfis.MARCADOR_PAPEL in item:
                conteudo = textos[perfis.MARCADOR_PAPEL].read_text(encoding="utf-8")
                item = item.replace(perfis.MARCADOR_PAPEL, conteudo)
            esperado.append(item)
        return recebido, esperado, textos, linha

    def test_claude_recebe_o_texto_do_papel_inteiro(self):
        recebido, esperado, _, _ = self.roda("code-reviewer")
        self.assertEqual(recebido, esperado)
        self.assertEqual(recebido[recebido.index("--append-system-prompt") + 1], TEXTO_HOSTIL)
        self.assertEqual(recebido[:2], ["--no-save-config", "--"])
        self.assertEqual(recebido[2], "claude")
        self.assertEqual(recebido[-1], "Sessao de medicao: leia 'x' e $(responda) OK.")

    def test_claude_o_settings_chega_como_json_valido(self):
        recebido, _, _, _ = self.roda("code-reviewer")
        config = json.loads(recebido[recebido.index("--settings") + 1])
        self.assertIn("$HOME/.claude/hooks/check_style_prohibitions.py",
                      config["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertIs(config["promptSuggestionEnabled"], False)

    def test_codex_recebe_a_string_toml_que_volta_ao_texto(self):
        recebido, esperado, _, _ = self.roda("backend")
        self.assertEqual(recebido, esperado)
        argumento = recebido[-2]
        self.assertTrue(argumento.startswith("developer_instructions="))
        valor = tomllib.loads("x = " + argumento.split("=", 1)[1])["x"]
        self.assertEqual(valor, TEXTO_HOSTIL)
        self.assertIn('web_search="disabled"', recebido)

    def test_antigravity_recebe_o_argv_sem_texto_de_papel(self):
        recebido, esperado, textos, _ = self.roda("docstrings")
        self.assertEqual(recebido, esperado)
        self.assertEqual(textos, {})

    def test_a_linha_e_uma_linha_so_sem_controle(self):
        for chave in ("code-reviewer", "backend", "docstrings"):
            with self.subTest(chave=chave):
                _, _, _, linha = self.roda(chave)
                self.assertIsNone(re.search(r"[\x00-\x1f\x7f-\x9f  ]", linha), repr(linha))
                self.assertTrue(linha.startswith(shlex.quote(self.ai_jail.as_posix()) + " --no-save-config -- "))
                self.assertNotIn("_jail", linha)

    def test_o_texto_hostil_nao_aparece_literal_na_linha(self):
        _, _, _, linha = self.roda("code-reviewer")
        self.assertNotIn("começa com traço", linha)
        self.assertLess(len(linha), 4000)

    def test_nada_foi_executado_pelo_shell(self):
        """O $(echo pwn) do texto, do prompt e da pasta nunca roda.
        The $(echo pwn) in the text, the prompt and the folder never runs."""
        recebido, _, _, _ = self.roda("code-reviewer")
        self.assertIn("$(echo pwn)", TEXTO_HOSTIL)
        self.assertIn("$(echo pwn)", recebido[recebido.index("--append-system-prompt") + 1])
        self.assertTrue(Path(self.pasta_textos).is_dir())

    def test_sem_worktree_nao_leva_a_opcao(self):
        recebido, _, _, linha = self.roda("backend", worktree=False)
        self.assertNotIn("--worktree", recebido)
        self.assertNotIn("--worktree", linha)

    def test_com_worktree_a_opcao_vem_antes_do_separador(self):
        recebido, _, _, _ = self.roda("backend", worktree=True)
        self.assertEqual(recebido[:3], ["--no-save-config", "--worktree", "--"])

    def test_a_abertura_nunca_grava_perfil(self):
        for worktree in (False, True):
            recebido, _, _, _ = self.roda("docstrings", worktree=worktree)
            self.assertIn("--no-save-config", recebido)

    def test_funciona_sem_a_funcao_jail_e_ignora_alias_e_funcao_do_bashrc(self):
        """No Orca o shell lê o ~/.bashrc: alias e função com nome do ai-jail não podem interferir.
        In Orca the shell reads ~/.bashrc: an alias or function named like ai-jail must not interfere."""
        bashrc = "ai-jail() { echo pwn; }\nshopt -s expand_aliases\nalias ai-jail='echo pwn'\n"
        recebido, esperado, _, _ = self.roda("backend", bashrc=bashrc)
        self.assertEqual(recebido, esperado)

    def test_a_funcao_jail_nao_existe_e_nao_e_preciso(self):
        processo = self.bash_limpo("type _jail")
        self.assertNotEqual(processo.returncode, 0)
        self.roda("backend")

    def test_marcador_sem_arquivo_e_erro_antes_do_shell(self):
        agente = AGENTES["code-reviewer"]
        argv = perfis.montar_argv(agente, self.contexto(agente))
        with self.assertRaises(perfis.PerfilInvalido):
            perfis.linha_de_shell(argv, {}, self.ai_jail, False)

    def test_argumento_com_quebra_de_linha_e_recusado(self):
        for argumento in ("a\nb", "a\x00b", "a\x1bb", "a b"):
            with self.subTest(argumento=argumento):
                with self.assertRaises(perfis.PerfilInvalido):
                    perfis.linha_de_shell(["claude", argumento], {}, self.ai_jail, False)


if __name__ == "__main__":
    unittest.main()
