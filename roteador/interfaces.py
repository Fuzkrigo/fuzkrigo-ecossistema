"""As peças que o núcleo usa e que outros briefings implementam (briefing 2d-4, seção 1.5).
The pieces the core uses and that other briefings implement (briefing 2d-4, section 1.5).

Cada uma é um `typing.Protocol`: o núcleo depende do contrato, e os testes entram com
versões falsas (`roteador/tests/falsos.py`). O adaptador é do 2d-5, o git e o Gate do
2d-6 e o planejador do 2d-6 e do 2d-7. O terminal do roteador é `terminal.py`.
Each is a `typing.Protocol`: the core depends on the contract, and the tests bring
fake versions (`roteador/tests/falsos.py`). The adapter is 2d-5, git and the Gate are
2d-6 and the planner is 2d-6 and 2d-7. The router terminal is `terminal.py`.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from roteador.plano import Plano


@dataclass(frozen=True)
class Bloco:
    """Um bloco de commit: o título e os comandos prontos para digitar ou executar.
    O conteúdo real é do 2d-6; o texto vem do git e é limpo antes de aparecer (I8).
    A commit block: the title and the commands ready to type or run. The real content
    is 2d-6's; the text comes from git and is cleaned before it shows up (I8)."""

    titulo: str
    comandos: tuple[str, ...]


class Adaptador(Protocol):
    """Abre, escuta, digita e fecha janelas (2d-5) / Opens, listens to, types into and closes windows."""

    def abrir(self, titulo: str, pasta: Path, linha: str) -> str:
        """Abre uma janela rodando `linha` em `pasta`; devolve o identificador.
        A `linha` já começa com o caminho absoluto do `ai-jail` (vem de `perfis.linha_de_shell`):
        o adaptador não a prefixa de novo e a roda em `pasta` como `command cd -- <pasta> && command exec
        <linha>` (`adaptadores.comando_da_janela`). `titulo` é só identificadores validados.
        Opens a window running `linha` in `pasta`; returns the identifier. The `linha` already
        starts with the absolute path of `ai-jail` (from `perfis.linha_de_shell`): the adapter does
        not prefix it again and runs it in `pasta` as `command cd -- <pasta> && command exec <linha>`
        (`adaptadores.comando_da_janela`). `titulo` is validated identifiers only."""

    def pronto(self, ident: str, timeout_s: float) -> bool: ...

    def digitar(self, ident: str, linha: str) -> bool:
        """Digita `linha` e o Enter; False se a plataforma recusou (o Orca, com um menu de
        permissão ou de confiança na tela, ou com o handle velho). False deixa a linha pendente.
        Types `linha` and Enter; False if the platform refused (Orca, with a permission or trust
        menu on screen, or with a stale handle). False leaves the line pending."""

    def vivo(self, ident: str) -> bool: ...

    def fechar(self, ident: str) -> None: ...

    def causa_da_saida(self, ident: str) -> str | None:
        """Por que a janela fechou, para o evento `janela_abandonada`: o Orca diz `exited`,
        `operator_close` ou `desconhecido`; o tmux não sabe e devolve None.
        Why the window closed, for the `janela_abandonada` event: Orca says `exited`,
        `operator_close` or `desconhecido`; tmux does not know and returns None."""


class Git(Protocol):
    """Worktrees, snapshots, junção, Gate e commits, fora da caixa (2d-6).
    Worktrees, snapshots, join, Gate and commits, outside the jail."""

    def worktree_da_issue(self) -> Path: ...

    def preparar_faixas(self, plano: Plano) -> dict[str, Path]: ...

    def preparar_volta(self, faixa: str) -> Path: ...

    def conferir_faixa(self, faixa: str, tarefas: tuple[str, ...]) -> list[str]:
        """Os problemas do diff da faixa; lista vazia se está tudo certo.
        The problems in the lane diff; an empty list if all is well."""

    def juntar(self) -> list[str]:
        """Os arquivos em conflito; lista vazia se juntou limpo.
        The conflicting files; an empty list if the join was clean."""

    def snapshot(self, etapa: str) -> str: ...

    def gate(self) -> tuple[int, str]: ...

    def blocos_de_commit(self) -> list[Bloco]: ...

    def executar_commit(self, bloco: Bloco) -> None: ...


class Planejador(Protocol):
    """Lê o plano do `tasks.md` (2d-6 e 2d-7) / Reads the plan from `tasks.md`."""

    def ler_plano(self, worktree: Path) -> Plano: ...


class Interface(Protocol):
    """O terminal do roteador, a única peça que fala com o usuário / The router terminal."""

    def mostrar(self, linha: str) -> None: ...

    def perguntar(self, titulo: str, linhas: list[str], opcoes: dict[str, str]) -> str:
        """Mostra o título, as linhas e as opções; devolve a chave da opção escolhida.
        Shows the title, lines and options; returns the chosen option's key."""

    def pedir_texto(self, titulo: str) -> str: ...


class Relogio(Protocol):
    """O tempo entra por aqui, para os testes não dormirem / Time comes in here so tests do not sleep."""

    def agora(self) -> float: ...

    def dormir(self, segundos: float) -> None: ...
