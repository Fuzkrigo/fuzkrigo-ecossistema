"""Executáveis conferidos antes de usar (briefing 2d-5a, seção 1.1; invariante I3).
Executables checked before use (briefing 2d-5a, section 1.1; invariant I3).

O roteador roda fora da caixa. Se o `ai-jail`, o `tmux` ou o `orca` que ele chama morasse
numa pasta que a caixa grava, ou numa pasta que outro usuário ou grupo escreve, um agente
trocaria o programa e ele rodaria fora da caixa. `resolver` acha o programa, segue os links
até o arquivo real e recusa o que um agente poderia ter trocado.
The router runs outside the jail. If the `ai-jail`, `tmux` or `orca` it calls lived in a
folder the jail writes to, or one that another user or group can write, an agent would swap
the program and it would run outside the jail. `resolver` finds the program, follows links to
the real file and refuses whatever an agent could have swapped.
"""
import os
import shutil
from pathlib import Path

from roteador.catalogo import tem_controle
from roteador.estado import PASTAS_DE_AGENTE
from roteador.limpeza import linha_segura

# Montagens com escrita dentro da caixa, relativas à home: o que o `ai-jail --dry-run` mostrou
# no `orquestra-teste` para claude, codex e agy (sondas 2d-5, S1, 07/12), mais a pasta das
# worktrees das faixas. ~/.orca e ~/.orca-remote NÃO estão aqui: não existem dentro da caixa.
# Mounts with write access inside the jail, relative to home: what `ai-jail --dry-run` showed
# in `orquestra-teste` for claude, codex and agy (2d-5 probes, S1, Dec 7), plus the lane
# worktrees folder. ~/.orca and ~/.orca-remote are NOT here: they do not exist inside the jail.
PASTAS_DA_CAIXA_COM_ESCRITA = (
    *PASTAS_DE_AGENTE, ".claude.json", ".local/share/ai-jail/cache", "code/fuzkrigo-worktrees",
)
ESCRITA_DE_GRUPO_OU_OUTROS = 0o022


class ExecutavelRecusado(Exception):
    """O executável não existe ou um agente poderia tê-lo trocado; a mensagem sai limpa.
    The executable does not exist or an agent could have swapped it; the message comes out clean."""


def _recusa(nome, motivo):
    return ExecutavelRecusado(f"executável '{linha_segura(str(nome), 60)}' recusado: {motivo}")


def _dentro_de(caminho, pasta):
    return caminho == pasta or pasta in caminho.parents


def _pastas_proibidas(home, proibidas):
    """Cada pasta da caixa, como escrita e já resolvida, mais as que o roteador passou.
    Each jail folder, as written and already resolved, plus those the router passed."""
    pastas = {Path(home) / relativa for relativa in PASTAS_DA_CAIXA_COM_ESCRITA}
    pastas |= {Path(item) for item in proibidas}
    return pastas | {Path(os.path.realpath(pasta)) for pasta in pastas}


def _conferir_escrita(nome, real, achado):
    """Em POSIX, o arquivo real e as pastas dele e do link não aceitam escrita de grupo/outros.
    No Windows `st_mode` não representa as ACLs (arquivo sempre sai 0o666); o roteador roda no
    WSL, então a checagem só vale em POSIX.
    On POSIX, the real file and the folders of it and of the link refuse group/other writes.
    On Windows `st_mode` does not represent ACLs (a file always reads 0o666); the router runs
    on WSL, so the check only applies on POSIX."""
    if os.name != "posix":
        return
    for caminho in (real, real.parent, achado.parent):
        if os.stat(caminho).st_mode & ESCRITA_DE_GRUPO_OU_OUTROS:
            raise _recusa(nome, f"{linha_segura(str(caminho), 120)} tem escrita para grupo ou outros")


def resolver(nome, home, proibidas=(), path=None):
    """O `Path` absoluto e real do executável `nome`, ou `ExecutavelRecusado`.
    `proibidas` são pastas a mais (o roteador passa a worktree da issue); `path` troca o PATH.
    The absolute, real `Path` of executable `nome`, or `ExecutavelRecusado`. `proibidas` are
    extra folders (the router passes the issue worktree); `path` replaces PATH."""
    if not isinstance(nome, str) or not nome or tem_controle(nome):
        raise _recusa(nome, "nome vazio ou com caractere de controle")
    encontrado = shutil.which(nome, path=path)
    if encontrado is None:
        raise _recusa(nome, "não achei um arquivo executável")
    achado = Path(os.path.abspath(encontrado))
    real = Path(os.path.realpath(encontrado))
    pastas = _pastas_proibidas(home, proibidas)
    for caminho in (achado, real):
        for pasta in pastas:
            if _dentro_de(caminho, pasta):
                raise _recusa(nome, f"{linha_segura(str(caminho), 120)} fica numa pasta que agente grava")
    _conferir_escrita(nome, real, achado)
    return real
