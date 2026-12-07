"""Testes de `e_worktree_ligada`, com git de verdade (briefing 2d-5a, seção 1.2; invariante I4).
Tests for `e_worktree_ligada`, with real git (briefing 2d-5a, section 1.2; invariant I4).

O roteador decide o `--worktree` lendo arquivos, sem executar git fora da caixa. Aqui o git só
prepara o cenário.
The router decides `--worktree` by reading files, without running git outside the jail. Here
git only prepares the scenario.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from roteador.tests.apoio import PODE_CRIAR_LINK
from roteador.worktree import e_worktree_ligada

SEM_LINK = unittest.skipUnless(
    PODE_CRIAR_LINK, "criar link simbólico exige privilégio / creating symlinks needs a privilege",
)


@unittest.skipUnless(
    os.name == "posix",
    "o roteador roda no WSL; o Git do Windows marca o .git como oculto / the router runs on WSL; "
    "Git for Windows marks .git as hidden",
)
@unittest.skipUnless(shutil.which("git"), "sem git no PATH / no git on PATH")
class WorktreeLigada(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "HOME": str(self.base), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        self.lane = self.worktree("lane")

    def git(self, pasta, *args):
        processo = subprocess.run(
            ["git", "-C", str(pasta), *args], env=self.env, capture_output=True, text=True,
            check=False,
        )
        if processo.returncode != 0:
            self.skipTest(f"o git não preparou o cenário: {processo.stderr.strip()}")

    def worktree(self, nome):
        destino = self.base / nome
        self.git(self.repo, "worktree", "add", "-q", str(destino), "-b", nome)
        return destino

    @property
    def pasta_git(self):
        return self.repo / ".git" / "worktrees" / "lane"

    def troca_o_arquivo_git(self, conteudo):
        (self.lane / ".git").write_text(conteudo, encoding="utf-8")

    # -- o que é verdade / what is true --

    def test_a_worktree_ligada_e_verdadeira(self):
        self.assertTrue(e_worktree_ligada(self.lane))

    def test_aceita_a_pasta_como_str(self):
        self.assertTrue(e_worktree_ligada(str(self.lane)))

    def test_gitdir_relativo_vale_a_partir_da_pasta(self):
        relativo = os.path.relpath(self.pasta_git, self.lane).replace(os.sep, "/")
        self.troca_o_arquivo_git(f"gitdir: {relativo}\n")
        self.assertTrue(e_worktree_ligada(self.lane))

    def test_a_volta_relativa_vale_a_partir_da_pasta_git(self):
        relativo = os.path.relpath(self.lane / ".git", self.pasta_git).replace(os.sep, "/")
        (self.pasta_git / "gitdir").write_text(relativo + "\n", encoding="utf-8")
        self.assertTrue(e_worktree_ligada(self.lane))

    # -- o que é falso / what is false --

    def test_o_repositorio_principal_e_falso(self):
        self.assertFalse(e_worktree_ligada(self.repo))

    def test_uma_subpasta_da_worktree_e_falsa(self):
        sub = self.lane / "sub"
        sub.mkdir()
        self.assertFalse(e_worktree_ligada(sub))

    def test_pasta_sem_git_e_falsa(self):
        (self.base / "solta").mkdir()
        self.assertFalse(e_worktree_ligada(self.base / "solta"))

    def test_pasta_que_nao_existe_e_falsa(self):
        self.assertFalse(e_worktree_ligada(self.base / "nao-existe"))

    @SEM_LINK
    def test_dot_git_que_e_link_e_falso(self):
        original = self.base / "git-copiado"
        shutil.copy(self.lane / ".git", original)
        (self.lane / ".git").unlink()
        (self.lane / ".git").symlink_to(original)
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_dot_git_que_e_pasta_e_falso(self):
        (self.lane / ".git").unlink()
        (self.lane / ".git").mkdir()
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_gitdir_para_pasta_fora_de_worktrees_e_falso(self):
        alvo = self.base / "x" / "y"
        alvo.mkdir(parents=True)
        self.troca_o_arquivo_git(f"gitdir: {alvo}\n")
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_gitdir_para_pasta_que_nao_existe_e_falso(self):
        self.troca_o_arquivo_git(f"gitdir: {self.base / 'fantasma' / 'worktrees' / 'lane'}\n")
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_commondir_trocado_e_falso(self):
        outro = self.base / "outro"
        outro.mkdir()
        self.git(outro, "init", "-q", "-b", "main")
        (self.pasta_git / "commondir").write_text(f"{outro / '.git'}\n", encoding="utf-8")
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_sem_commondir_e_falso(self):
        (self.pasta_git / "commondir").unlink()
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_a_volta_apontando_para_outra_worktree_e_falsa(self):
        """Tudo certo, menos a volta: aponta para o .git de OUTRA worktree que existe.
        Everything right but the back link: it points to ANOTHER existing worktree's .git."""
        outra = self.worktree("outra")
        (self.pasta_git / "gitdir").write_text(f"{outra / '.git'}\n", encoding="utf-8")
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_a_volta_que_nao_existe_e_falsa(self):
        (self.pasta_git / "gitdir").write_text(f"{self.base / 'sumiu' / '.git'}\n", encoding="utf-8")
        self.assertFalse(e_worktree_ligada(self.lane))

    def test_conteudo_fora_do_formato_e_falso(self):
        casos = {
            "sem prefixo": f"{self.pasta_git}\n",
            "duas linhas": f"gitdir: {self.pasta_git}\nextra\n",
            "vazio": "",
            "grande demais": "gitdir: " + "a" * 5000 + "\n",
        }
        for nome, conteudo in casos.items():
            with self.subTest(nome):
                self.troca_o_arquivo_git(conteudo)
                self.assertFalse(e_worktree_ligada(self.lane))

    def test_conteudo_que_nao_e_utf8_e_falso(self):
        (self.lane / ".git").write_bytes(b"gitdir: \xff\xfe\n")
        self.assertFalse(e_worktree_ligada(self.lane))


if __name__ == "__main__":
    unittest.main()
