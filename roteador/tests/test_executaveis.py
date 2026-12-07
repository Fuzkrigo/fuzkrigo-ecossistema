"""Testes dos executáveis conferidos (briefing 2d-5a, seção 1.1; invariante I3).
Tests for the checked executables (briefing 2d-5a, section 1.1; invariant I3).

O roteador roda fora da caixa. Se o `ai-jail`, o `tmux` ou o `orca` que ele chama morasse
numa pasta que a caixa grava, um agente trocaria o programa e ele rodaria fora da caixa.
The router runs outside the jail. If the `ai-jail`, `tmux` or `orca` it calls lived in a
folder the jail writes to, an agent would swap the program and it would run outside the jail.

O modo POSIX (`st_mode`) só significa algo no Linux; o roteador roda no WSL. / The POSIX mode
only means something on Linux; the router runs on WSL.
"""
import os
import tempfile
import unittest
from pathlib import Path

from roteador import executaveis

POSIX = unittest.skipUnless(
    os.name == "posix", "modo POSIX só existe no Linux / POSIX mode exists only on Linux",
)


def _pasta(caminho, modo=0o755):
    caminho.mkdir(parents=True, exist_ok=True)
    caminho.chmod(modo)
    return caminho


@POSIX
class ExecutaveisConferidos(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.home = _pasta(self.base / "home")
        self.bin = _pasta(self.base / "bin")

    def criar(self, pasta, nome="prog", modo=0o755):
        if not pasta.exists():
            _pasta(pasta)
        arquivo = pasta / nome
        arquivo.write_text("#!/bin/sh\n", encoding="utf-8")
        arquivo.chmod(modo)
        return arquivo

    def resolver(self, nome="prog", pasta=None, **extra):
        return executaveis.resolver(nome, self.home, path=str(pasta or self.bin), **extra)

    def assertRecusa(self, texto=None, **extra):
        with self.assertRaises(executaveis.ExecutavelRecusado) as contexto:
            self.resolver(**extra)
        if texto:
            self.assertIn(texto, str(contexto.exception))
        return str(contexto.exception)

    def test_acha_um_executavel_comum_e_devolve_o_caminho_absoluto_real(self):
        esperado = self.criar(self.bin)
        self.assertEqual(self.resolver(), esperado)
        self.assertTrue(self.resolver().is_absolute())

    def test_um_link_vira_o_arquivo_real(self):
        real = self.criar(_pasta(self.base / "real"), "de-verdade")
        (self.bin / "prog").symlink_to(real)
        self.assertEqual(self.resolver(), real)

    def test_nao_achar_e_recusa_com_o_nome(self):
        self.assertRecusa("prog")

    def test_arquivo_sem_permissao_de_executar_e_recusado(self):
        self.criar(self.bin, modo=0o644)
        self.assertRecusa("prog")

    def test_pasta_com_o_nome_do_programa_e_recusada(self):
        _pasta(self.bin / "prog")
        self.assertRecusa("prog")

    def test_cada_pasta_que_a_caixa_grava_e_recusada(self):
        for relativa in (".claude", ".codex", ".gemini", "code/fuzkrigo-worktrees",
                         ".local/share/ai-jail/cache/xdg", ".local/share/ai-jail/cache"):
            with self.subTest(pasta=relativa):
                pasta = self.home / relativa / "bin"
                self.criar(pasta)
                self.assertRecusa("prog", pasta=pasta)

    def test_a_pasta_do_gemini_em_especial(self):
        pasta = self.home / ".gemini" / "bin"
        self.criar(pasta)
        self.assertRecusa(pasta=pasta)

    def test_pasta_proibida_passada_pelo_roteador_e_recusada(self):
        worktree = self.base / "worktree"
        self.criar(worktree / "bin")
        self.assertRecusa(pasta=worktree / "bin", proibidas=(worktree,))

    def test_link_que_aponta_para_dentro_de_pasta_da_caixa_e_recusado(self):
        real = self.criar(self.home / ".claude" / "bin", "prog")
        (self.bin / "prog").symlink_to(real)
        self.assertRecusa()

    def test_arquivo_com_escrita_para_grupo_ou_outros_e_recusado(self):
        for modo in (0o775, 0o757, 0o777):
            with self.subTest(modo=oct(modo)):
                self.criar(self.bin, modo=modo)
                self.assertRecusa("escrita")

    def test_pasta_com_escrita_para_grupo_ou_outros_e_recusada(self):
        for modo in (0o775, 0o757, 0o777):
            with self.subTest(modo=oct(modo)):
                pasta = _pasta(self.base / f"aberta-{modo:o}", modo)
                self.criar(pasta)
                self.assertRecusa("escrita", pasta=pasta)

    def test_pasta_do_arquivo_real_tambem_e_conferida(self):
        real = self.criar(_pasta(self.base / "real", 0o777), "de-verdade")
        (self.bin / "prog").symlink_to(real)
        self.assertRecusa("escrita")

    def test_link_numa_pasta_com_escrita_para_grupo_ou_outros_e_recusado(self):
        # O arquivo real e a pasta dele são bons; só a pasta do link está aberta.
        # The real file and its folder are fine; only the link's folder is open.
        real = self.criar(_pasta(self.base / "real"), "de-verdade")
        aberta = _pasta(self.base / "aberta", 0o777)
        (aberta / "prog").symlink_to(real)
        self.assertRecusa("escrita", pasta=aberta)

    def test_pasta_da_caixa_que_e_um_link_vale_pelo_alvo(self):
        # `~/code/fuzkrigo-worktrees` apontando para fora da home: a caixa grava no alvo.
        # `~/code/fuzkrigo-worktrees` pointing outside home: the jail writes to the target.
        alvo = _pasta(self.base / "outro" / "bin")
        self.criar(alvo)
        _pasta(self.home / "code")
        (self.home / "code" / "fuzkrigo-worktrees").symlink_to(alvo.parent)
        self.assertRecusa("prog", pasta=alvo)

    def test_o_wrapper_do_orca_em_home_orca_e_aceito(self):
        """~/.orca e ~/.orca-remote ficam fora da caixa (S1) e o wrapper 0700 vale.
        ~/.orca and ~/.orca-remote are outside the jail (S1) and the 0700 wrapper is fine."""
        pasta = _pasta(self.home / ".orca" / "cli" / "bin", 0o700)
        orca = self.criar(pasta, "orca", 0o700)
        self.assertEqual(executaveis.resolver(str(orca), self.home), orca)

    def test_orca_nao_fica_dentro_de_nenhuma_pasta_que_a_caixa_grava(self):
        for orca in (Path(".orca"), Path(".orca-remote"), Path(".orca/cli/bin")):
            for pasta in executaveis.PASTAS_DA_CAIXA_COM_ESCRITA:
                with self.subTest(orca=str(orca), pasta=pasta):
                    self.assertFalse(orca.is_relative_to(pasta))
                    self.assertFalse(Path(pasta).is_relative_to(orca))

    def test_a_constante_cita_as_pastas_do_s1(self):
        esperadas = {".claude", ".claude.json", ".codex", ".gemini",
                     ".local/share/ai-jail/cache", "code/fuzkrigo-worktrees"}
        self.assertEqual(set(executaveis.PASTAS_DA_CAIXA_COM_ESCRITA), esperadas)

    def test_a_mensagem_de_recusa_sai_limpa(self):
        texto = self.assertRecusa(pasta=self.bin, proibidas=())
        self.assertNotRegex(texto, r"[\x00-\x1f\x7f-\x9f]")


class ExecutaveisSemPosix(unittest.TestCase):
    def test_nome_com_controle_e_recusado_sem_procurar(self):
        with self.assertRaises(executaveis.ExecutavelRecusado):
            executaveis.resolver("pro\ng", Path(tempfile.gettempdir()))


if __name__ == "__main__":
    unittest.main()
