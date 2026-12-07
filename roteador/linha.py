"""python3 -m roteador.linha: mostra a linha de shell de um agente.
python3 -m roteador.linha: shows an agent's shell line.

Serve à medição da Parte 3 e aos testes. Saída 0 com a linha; 2 com erro de
argumento, com a mensagem no stderr; 1 com falha de catálogo, texto ou disco.
It serves the Part 3 measurement and the tests. Exit 0 with the line; 2 on an
argument error, with the message on stderr; 1 on a catalog, text or disk failure.
"""
import argparse
import sys
import uuid
from pathlib import Path

from roteador import catalogo, executaveis, papel, perfis

RAIZ = Path(__file__).resolve().parent.parent
PROMPT_DE_MEDICAO = "Sessao de medicao do roteador. Responda apenas OK."


def _parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m roteador.linha",
        description="Mostra a linha de shell de um agente do catálogo.",
    )
    parser.add_argument("chave", help="chave do agente no catálogo")
    parser.add_argument("--issue", required=True)
    parser.add_argument("--no", required=True)
    parser.add_argument("--tarefa")
    parser.add_argument("--rodada", required=True, type=int)
    parser.add_argument("--pasta-textos", required=True, type=Path)
    parser.add_argument(
        "--gravar-agente-agy", action="store_true",
        help="grava o agent.md do Antigravity em ~/.gemini/config/agents (sem seguir link)",
    )
    return parser


def _gerar(args):
    """Valida tudo, grava os textos e devolve a linha / Validates, writes texts, returns the line."""
    agentes = catalogo.carregar(RAIZ)
    if args.chave not in agentes:
        raise perfis.PerfilInvalido(
            f"agente desconhecido: '{args.chave}'; os do catálogo: {sorted(agentes)}",
        )
    agente = agentes[args.chave]
    contexto = perfis.Contexto(
        issue=args.issue, no=args.no, tarefa=args.tarefa, rodada=args.rodada,
        id_sessao=str(uuid.uuid4()) if agente.cli == "claude" else None,
        prompt_inicial=PROMPT_DE_MEDICAO,
        home=Path.home(), pasta_textos=args.pasta_textos,
    )
    argv = perfis.montar_argv(agente, contexto)
    textos = {}
    if agente.cli != "agy":
        textos = perfis.gravar_texto_do_papel(agente, contexto, papel.texto_do_papel(agente, RAIZ))
    elif args.gravar_agente_agy:
        perfis.gravar_agente_agy(agente, RAIZ, Path.home())
    ai_jail = executaveis.resolver("ai-jail", Path.home())
    return perfis.linha_de_shell(argv, textos, ai_jail, False)


def main(argv=None):
    """Ponto de entrada; devolve o código de saída / Entry point; returns the exit code."""
    try:
        args = _parser().parse_args(argv)
    except SystemExit as saida:
        return saida.code if isinstance(saida.code, int) else 0
    try:
        linha = _gerar(args)
    except perfis.PerfilInvalido as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 2
    except (catalogo.CatalogoInvalido, papel.PapelInvalido, executaveis.ExecutavelRecusado, OSError) as erro:
        print(f"falha: {erro}", file=sys.stderr)
        return 1
    print(linha)
    return 0


if __name__ == "__main__":
    sys.exit(main())
