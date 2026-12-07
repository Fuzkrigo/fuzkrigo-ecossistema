"""python3 -m roteador.fumaca: o teste de fumaça de cada adaptador (briefing 2d-5a, seção 1.7; Orca no 2d-5b).
python3 -m roteador.fumaca: each adapter's smoke test (briefing 2d-5a, section 1.7; Orca in 2d-5b).

Repete pelo código o teste O5: para cada agente, abre a janela de verdade, espera a primeira
entrega (um arquivo), vê a janela ficar pronta, digita a segunda linha, espera a segunda entrega e
fecha. Sai 0 só se toda etapa de todo agente passou. Quem roda é o usuário, fora da caixa, depois
de conferir o PR: é código novo falando com agentes de verdade.
Repeats test O5 through code: for each agent, opens the real window, waits for the first delivery
(a file), sees the window become ready, types the second line, waits for the second delivery and
closes. Exits 0 only if every step of every agent passed. The user runs it, outside the jail, after
checking the PR: it is new code talking to real agents.

Com `--plataforma orca`, a CLI do Orca vem do `ORCA_CLI_COMMAND` ou de `~/.orca/cli/bin/orca`,
nunca do PATH: rode numa aba de shell do Orca.
With `--plataforma orca`, the Orca CLI comes from `ORCA_CLI_COMMAND` or `~/.orca/cli/bin/orca`,
never from PATH: run it in an Orca shell tab.

Os arquivos de entrega levam um id da execução no nome: ficam no repositório de teste, e sem o id uma
segunda execução aceitaria os da primeira.
The delivery files carry a run id in the name: they stay in the test repository, and without the id a
second run would accept the first one's.
"""
import argparse
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from roteador import caixa, catalogo, escrita, executaveis, lancador, mensagens, papel
from roteador.adaptadores import AdaptadorErro
from roteador.adaptadores.orca import AdaptadorOrca, caminho_da_cli
from roteador.adaptadores.tmux import SOCKET_PADRAO, AdaptadorTmux
from roteador.estado import Estado, EstadoRecusado
from roteador.limpeza import linha_segura
from roteador.linha import RAIZ
from roteador.relogio import RelogioDoSistema

AGENTES_PADRAO = ("orquestrador", "backend", "docstrings")
PLATAFORMAS = ("tmux", "orca")
ETAPAS = ("abriu", "entrega 1", "pronto", "digitou", "entrega 2", "fechou")
OK, FALHOU, PULADA = "ok", "FALHOU", "-"
PASTA_DA_FUMACA = (".orquestra", "fumaca")
PROMPT_1 = ("Teste de fumaca do roteador. Crie o arquivo {caminho} contendo apenas OK e pare.")
PROMPT_2 = "Agora crie {caminho} contendo apenas OK2 e pare."
INTERVALO_S = 1.0
ESPERA_DO_FECHAMENTO_S = 10.0
LIMITE_DA_ENTREGA = 1024
TIMEOUT_PADRAO_S = 300


class ArgumentoInvalido(Exception):
    """Argumento fora da regra; a fumaça sai com 2 / Argument out of the rule; the run exits with 2."""


@dataclass(frozen=True)
class Dependencias:
    """O que a fumaça usa do mundo; os testes trocam tudo por falsos.
    What the smoke run uses from the world; the tests swap everything for fakes."""

    resolver: Callable[..., Path]
    conferir_perfil: Callable[..., Any]
    criar_adaptador: Callable[..., Any]
    relogio: Any
    home: Path
    ambiente: Mapping[str, str]


def _criar_adaptador(plataforma, programa, estado, relogio, sessao):
    """O Orca não usa relógio nem pasta de estado: o `terminal wait` conta o tempo sozinho.
    Orca uses neither clock nor state folder: `terminal wait` counts time by itself."""
    if plataforma == "orca":
        return AdaptadorOrca(programa)
    return AdaptadorTmux(programa, SOCKET_PADRAO, estado.pasta, relogio, sessao)


def dependencias_reais():
    return Dependencias(
        resolver=executaveis.resolver, conferir_perfil=caixa.conferir_perfil,
        criar_adaptador=_criar_adaptador, relogio=RelogioDoSistema(), home=Path.home(),
        ambiente=os.environ,
    )


def _parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m roteador.fumaca",
        description="Teste de fumaça: abre agentes de verdade pelo adaptador, digita e fecha.",
    )
    parser.add_argument("--plataforma", required=True, choices=PLATAFORMAS)
    parser.add_argument("--pasta", required=True, type=Path,
                        help="pasta com perfil do ai-jail para os três programas")
    parser.add_argument("--agentes", default=",".join(AGENTES_PADRAO))
    parser.add_argument("--timeout", type=int, default=TIMEOUT_PADRAO_S,
                        help="segundos de espera por cada entrega")
    return parser


def _conferir_argumentos(args, agentes):
    if not args.pasta.is_absolute() or not args.pasta.is_dir():
        raise ArgumentoInvalido("--pasta deve ser uma pasta absoluta que existe")
    chaves = args.agentes.split(",")
    desconhecidos = [chave for chave in chaves if chave not in agentes]
    if desconhecidos or len(set(chaves)) != len(chaves):
        raise ArgumentoInvalido(
            f"--agentes: desconhecido ou repetido ({linha_segura(','.join(desconhecidos) or args.agentes, 80)}); "
            f"os do catálogo: {sorted(agentes)}",
        )
    if args.timeout < 1:
        raise ArgumentoInvalido("--timeout deve ser de 1 segundo ou mais")
    return chaves


def tabela(linhas):
    """Uma linha por agente, uma coluna por etapa / One row per agent, one column per step."""
    cabecalho = ("agente", *ETAPAS)
    corpo = [(chave, *(etapas[etapa] for etapa in ETAPAS)) for chave, etapas in linhas]
    larguras = [max(len(linha[i]) for linha in (cabecalho, *corpo)) for i in range(len(cabecalho))]
    return "\n".join(
        "  ".join(celula.ljust(largura) for celula, largura in zip(linha, larguras)).rstrip()
        for linha in (cabecalho, *corpo)
    )


class Fumaca:
    def __init__(self, deps, adaptador, estado, pasta, catalogo_dos_agentes, ai_jail, timeout_s):
        self.deps, self.adaptador, self.estado, self.pasta = deps, adaptador, estado, pasta
        self.catalogo_dos_agentes, self.ai_jail, self.timeout_s = catalogo_dos_agentes, ai_jail, timeout_s
        self.relogio = deps.relogio
        self.id = uuid.uuid4().hex[:8]

    def _caminho(self, chave, numero):
        return f"{'/'.join(PASTA_DA_FUMACA)}/{chave}-{self.id}-{numero}.txt"

    def _esperar_entrega(self, chave, numero, esperado):
        partes = (*PASTA_DA_FUMACA, f"{chave}-{self.id}-{numero}.txt")
        limite = self.relogio.agora() + self.timeout_s
        while True:
            try:
                dados = escrita.ler_bytes(self.pasta, partes, LIMITE_DA_ENTREGA)
            except escrita.EscritaRecusada:
                return FALHOU
            if dados is not None and dados.decode("utf-8", "replace").strip() == esperado:
                return OK
            if self.relogio.agora() >= limite:
                return FALHOU
            self.relogio.dormir(INTERVALO_S)

    def _fechar(self, ident):
        self.adaptador.fechar(ident)
        limite = self.relogio.agora() + ESPERA_DO_FECHAMENTO_S
        while self.adaptador.vivo(ident):
            if self.relogio.agora() >= limite:
                return FALHOU
            self.relogio.dormir(INTERVALO_S)
        return OK

    def _abrir(self, chave):
        agente = self.catalogo_dos_agentes[chave]
        rodada = mensagens.Rodada("fumaca", "fumaca", chave, None, 1)
        prompt = PROMPT_1.format(caminho=self._caminho(chave, 1))
        linha, _, sha = lancador.abertura(
            agente, rodada, prompt, self.deps.home, self.estado.pasta / "textos", RAIZ,
            self.ai_jail, self.pasta,
        )
        lancador.conferir_antes_de_abrir(
            agente, self.deps.home, sha, self.ai_jail, self.pasta, self.deps.conferir_perfil,
        )
        return self.adaptador.abrir(f"fumaca-{chave}", self.pasta, linha)

    def _etapas(self, chave, ident, resultado):
        resultado["abriu"] = OK
        resultado["entrega 1"] = self._esperar_entrega(chave, 1, "OK")
        if resultado["entrega 1"] != OK:
            return
        if not self.adaptador.pronto(ident, self.timeout_s):
            resultado["pronto"] = FALHOU
            return
        resultado["pronto"] = OK
        if not self.adaptador.digitar(ident, PROMPT_2.format(caminho=self._caminho(chave, 2))):
            resultado["digitou"] = FALHOU
            return
        resultado["digitou"] = OK
        resultado["entrega 2"] = self._esperar_entrega(chave, 2, "OK2")

    def rodar_agente(self, chave):
        resultado = dict.fromkeys(ETAPAS, PULADA)
        ident = self._abrir(chave)
        try:
            self._etapas(chave, ident, resultado)
        finally:
            resultado["fechou"] = self._fechar(ident)
        return resultado

    def rodar(self, chaves):
        return [(chave, self.rodar_agente(chave)) for chave in chaves]


def _programa(plataforma, deps, pasta):
    """O tmux pelo PATH; o Orca pelo `ORCA_CLI_COMMAND` ou pelo wrapper, nunca pelo nome.
    Os dois passam por `executaveis.resolver`, com a pasta em `proibidas`.
    tmux through PATH; Orca through `ORCA_CLI_COMMAND` or the wrapper, never by name. Both go
    through `executaveis.resolver`, with the folder in `proibidas`."""
    nome = str(caminho_da_cli(deps.ambiente, deps.home)) if plataforma == "orca" else plataforma
    return deps.resolver(nome, deps.home, proibidas=(pasta,))


def _executar(args, agentes, chaves, deps):
    pasta = args.pasta
    ai_jail = deps.resolver("ai-jail", deps.home, proibidas=(pasta,))
    programa = _programa(args.plataforma, deps, pasta)
    estado = Estado.abrir(repo=pasta.name, issue="fumaca", worktree=pasta, home=deps.home)
    adaptador = deps.criar_adaptador(
        args.plataforma, programa, estado, deps.relogio, f"{pasta.name}-fumaca",
    )
    linhas = Fumaca(deps, adaptador, estado, pasta, agentes, ai_jail, args.timeout).rodar(chaves)
    print(tabela(linhas))
    passou = all(valor == OK for _, etapas in linhas for valor in etapas.values())
    print(f"\nfumaça: {'ok' if passou else FALHOU}")
    return 0 if passou else 1


def main(argv=None, dependencias=None):
    """Ponto de entrada; devolve o código de saída: 0 passou, 1 falhou, 2 argumento inválido.
    Entry point; returns the exit code: 0 passed, 1 failed, 2 invalid argument."""
    deps = dependencias or dependencias_reais()
    try:
        args = _parser().parse_args(argv)
    except SystemExit as saida:
        return saida.code if isinstance(saida.code, int) else 0
    try:
        agentes = catalogo.carregar(RAIZ)
        chaves = _conferir_argumentos(args, agentes)
        return _executar(args, agentes, chaves, deps)
    except ArgumentoInvalido as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2
    except (executaveis.ExecutavelRecusado, caixa.PerfilDaCaixa, lancador.AgenteAlterado, AdaptadorErro,
            EstadoRecusado, escrita.EscritaRecusada, catalogo.CatalogoInvalido, papel.PapelInvalido,
            OSError) as erro:
        print(f"falha: {linha_segura(str(erro), 400)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
