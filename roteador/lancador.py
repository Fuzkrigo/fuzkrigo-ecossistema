"""Monta a abertura de um agente: a linha de shell e o ID de sessão (briefing 2d-4, 1.5; 2d-5a, 1.3 e 1.4).
Builds an agent opening: the shell line and the session ID (briefing 2d-4, 1.5; 2d-5a, 1.3 and 1.4).

Usa `perfis.montar_argv` e `perfis.linha_de_shell`. Quem roda a linha dentro da caixa é o adaptador;
aqui só se monta e se confere. O ID de sessão do Claude é um `uuid4` gerado e devolvido para o estado;
Codex e Antigravity ficam sem ID (D1: toda reabertura é sessão nova). O Antigravity precisa do
`agent.md` gravado antes de abrir: `abertura` o grava e devolve o sha256, e `conferir_antes_de_abrir`
o lê de novo logo antes do adaptador abrir.
Uses `perfis.montar_argv` and `perfis.linha_de_shell`. Running the line inside the jail is the
adapter's job; here it is only built and checked. Claude's session ID is a generated `uuid4` handed
back to the state; Codex and Antigravity have no ID (D1: every reopening is a new session).
Antigravity needs `agent.md` written before opening: `abertura` writes it and returns the sha256,
and `conferir_antes_de_abrir` reads it again right before the adapter opens.
"""
import uuid

from roteador import escrita, papel, perfis
from roteador.worktree import e_worktree_ligada


class AgenteAlterado(Exception):
    """O `agent.md` mudou entre a gravação e a abertura: um agente mexeu no papel de outro.
    The `agent.md` changed between writing and opening: an agent tampered with another's role."""


def abertura(agente, rodada, prompt, home, pasta_textos, raiz_textos, ai_jail, pasta,
             gerar_sessao=uuid.uuid4):
    """Devolve (linha de shell, id de sessão ou None, sha256 do agent.md ou None).
    `ai_jail` é o caminho já conferido; `--worktree` entra se `pasta` é worktree ligada (lendo arquivos).
    Returns (shell line, session id or None, agent.md sha256 or None).
    `ai_jail` is the already checked path; `--worktree` goes in if `pasta` is a linked worktree (by reading files)."""
    sessao = str(gerar_sessao()) if agente.cli == "claude" else None
    contexto = perfis.Contexto(
        issue=rodada.issue, no=rodada.no, tarefa=rodada.tarefa, rodada=rodada.rodada,
        id_sessao=sessao, prompt_inicial=prompt, home=home, pasta_textos=pasta_textos,
    )
    argv = perfis.montar_argv(agente, contexto)
    textos, sha = {}, None
    if agente.cli == "agy":
        sha = perfis.gravar_agente_agy(agente, raiz_textos, home)
    else:
        textos = perfis.gravar_texto_do_papel(agente, contexto, papel.texto_do_papel(agente, raiz_textos))
    linha = perfis.linha_de_shell(argv, textos, ai_jail, e_worktree_ligada(pasta))
    return linha, sessao, sha


def conferir_antes_de_abrir(agente, home, sha, ai_jail, pasta, conferir_perfil):
    """O perfil do ai-jail e, no Antigravity, o sha256 do `agent.md`; nada abre se algo não confere.
    Levanta `PerfilDaCaixa` ou `AgenteAlterado`. O perfil roda primeiro: é a janela de segundos
    em que outro agente poderia reescrever o papel, e a leitura vem logo depois.
    The ai-jail profile and, on Antigravity, the `agent.md` sha256; nothing opens if something does
    not check out. Raises `PerfilDaCaixa` or `AgenteAlterado`. The profile runs first: it is the
    seconds-long window in which another agent could rewrite the role, and the read comes right after."""
    conferir_perfil(ai_jail, pasta, agente.cli)
    if sha is None:
        return
    try:
        atual = escrita.sha256_de(home, perfis.partes_do_agente_agy(agente))
    except escrita.EscritaRecusada as erro:
        raise AgenteAlterado(
            f"o agent.md de '{agente.chave}' virou link ou ficou ilegível antes da abertura: "
            f"um agente mexeu no papel de outro ({erro})",
        ) from erro
    if atual != sha:
        raise AgenteAlterado(
            f"o agent.md de '{agente.chave}' mudou ou sumiu entre a gravação e a abertura: "
            "um agente mexeu no papel de outro",
        )
