"""Conferência de worktree ligada, sem executar git (briefing 2d-5a, seção 1.2; invariante I4).
Linked-worktree check, without running git (briefing 2d-5a, section 1.2; invariant I4).

Equivale à `_linked_worktree_root` do `maquina/agentes.bash`, mas lendo arquivos: a `_jail` usa
`git rev-parse` numa pasta que agentes gravam, e o git rodaria fora da caixa. O arquivo `.git`
pode ter sido reescrito por um agente para o ai-jail montar outro repositório, então exige: `.git`
comum (não link), pasta git dentro de `<comum>/worktrees`, o `commondir` dela apontando para a
pasta comum e o `gitdir` dela (a volta) apontando de volta para este `.git`.
It mirrors `_linked_worktree_root` in `maquina/agentes.bash`, but reading files: `_jail` runs
`git rev-parse` in a folder agents write to, and git would run outside the jail. The `.git` file
may have been rewritten by an agent to make ai-jail mount another repository, so it requires: a
regular `.git` (not a link), a git dir inside `<common>/worktrees`, its `commondir` pointing at the
common folder and its `gitdir` (the back link) pointing back at this `.git`.
"""
import os
import stat
from pathlib import Path

LIMITE_DO_ARQUIVO_GIT = 4096
PREFIXO = "gitdir: "


def _ler_texto(caminho, limite=LIMITE_DO_ARQUIVO_GIT):
    """Até `limite` bytes em UTF-8, sem o `\\n` final; erro se passar do limite.
    Up to `limite` bytes in UTF-8, without the trailing `\\n`; error if over the limit."""
    with open(caminho, "rb") as arquivo:
        dados = arquivo.read(limite + 1)
    if len(dados) > limite:
        raise ValueError("arquivo grande demais")
    texto = dados.decode("utf-8")
    return texto[:-1] if texto.endswith("\n") else texto


def _a_partir_de(base, caminho):
    """Caminho relativo vale a partir de `base` / A relative path starts at `base`."""
    caminho = Path(caminho)
    return caminho if caminho.is_absolute() else base / caminho


def _pasta_git(pasta):
    """A pasta git que o `.git` da pasta cita, ou None se o arquivo estiver fora do formato.
    The git dir the folder's `.git` cites, or None if the file is out of shape."""
    arquivo = pasta / ".git"
    if not stat.S_ISREG(os.lstat(arquivo).st_mode):
        return None
    texto = _ler_texto(arquivo)
    if "\n" in texto or not texto.startswith(PREFIXO) or len(texto) == len(PREFIXO):
        return None
    return Path(os.path.realpath(_a_partir_de(pasta, texto[len(PREFIXO):])))


def _conferir(pasta):
    pasta_git = _pasta_git(pasta)
    if pasta_git is None or not pasta_git.is_dir() or pasta_git.parent.name != "worktrees":
        return False
    comum = _a_partir_de(pasta_git, _ler_texto(pasta_git / "commondir"))
    if not os.path.samefile(comum, pasta_git.parent.parent):
        return False
    volta = _a_partir_de(pasta_git, _ler_texto(pasta_git / "gitdir"))
    return os.path.samefile(volta, pasta / ".git")


def e_worktree_ligada(pasta) -> bool:
    """True só na raiz de uma worktree ligada legítima; na dúvida, False (modo mais fechado).
    True only at the root of a genuine linked worktree; when in doubt, False (the closest mode)."""
    try:
        return _conferir(Path(pasta))
    except (OSError, ValueError):
        return False
