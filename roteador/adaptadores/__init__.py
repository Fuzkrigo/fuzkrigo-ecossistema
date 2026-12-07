"""Adaptadores de plataforma: a mão do roteador fora da caixa (briefing 2d-5a, seção 1.6).
Platform adapters: the router's hand outside the jail (briefing 2d-5a, section 1.6).

O que os adaptadores compartilham: o erro, a validação de identificadores que viram argumento
de linha de comando e o comando que a janela roda. Os adaptadores são `tmux.py` (2d-5a) e
`orca.py` (2d-5b).
What the adapters share: the error, the validation of identifiers that become command-line
arguments and the command the window runs. The adapters are `tmux.py` (2d-5a) and `orca.py` (2d-5b).
"""
import re
import shlex
from pathlib import Path

from roteador.catalogo import tem_controle
from roteador.limpeza import linha_segura

PADRAO_DE_IDENTIFICADOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")


class AdaptadorErro(Exception):
    """O adaptador não conseguiu fazer a operação; a mensagem sai limpa (I8).
    The adapter could not do the operation; the message comes out clean (I8)."""


def identificador(campo, valor):
    """Letras, números e hífen, de 1 a 64, começando por letra ou número; senão `AdaptadorErro`.
    Letters, digits and hyphen, 1 to 64, starting with a letter or digit; otherwise `AdaptadorErro`."""
    if not isinstance(valor, str) or not PADRAO_DE_IDENTIFICADOR.fullmatch(valor):
        raise AdaptadorErro(
            f"{campo} fora da regra {PADRAO_DE_IDENTIFICADOR.pattern}: {linha_segura(str(valor), 40)!r}",
        )
    return valor


def comando_da_janela(pasta, linha):
    """`command cd -- <pasta> && command exec <linha>`, o comando que a janela roda (nos dois adaptadores).
    O `command` ignora alias e função chamados `cd` ou `exec` (o shell do Orca lê o ~/.bashrc, e no
    bash uma função com o nome de um builtin vence o builtin) e o `exec` faz o processo da janela
    ser o próprio `ai-jail`: quando o agente sai, a janela acaba.
    `pasta` precisa ser absoluta, existir e não ter caractere de controle; a `linha` já foi
    validada por `perfis`, e aqui só se barra o que a quebraria.
    `command cd -- <pasta> && command exec <linha>`, the command the window runs (in both adapters).
    `command` ignores an alias or function named `cd` or `exec` (Orca's shell reads ~/.bashrc, and in
    bash a function named like a builtin beats the builtin) and `exec` makes the window process
    `ai-jail` itself: when the agent exits, the window ends. `pasta` must
    be absolute, exist and have no control character; `linha` was already validated by `perfis`,
    and here only what would break it is refused."""
    if not isinstance(pasta, Path) or not pasta.is_absolute() or tem_controle(str(pasta)):
        raise AdaptadorErro(
            f"a pasta deve ser um Path absoluto, sem caractere de controle: {linha_segura(str(pasta), 80)!r}",
        )
    if not pasta.is_dir():
        raise AdaptadorErro(f"a pasta não existe: {linha_segura(str(pasta), 80)}")
    if not isinstance(linha, str) or not linha or tem_controle(linha):
        raise AdaptadorErro("a linha deve ser um texto de uma linha só, sem caractere de controle")
    return f"command cd -- {shlex.quote(pasta.as_posix())} && command exec {linha}"
