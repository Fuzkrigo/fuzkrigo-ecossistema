"""Monta a abertura de um agente: a linha de shell e o ID de sessão (briefing 2d-4, 1.5).
Builds an agent opening: the shell line and the session ID (briefing 2d-4, 1.5).

Usa `perfis.montar_argv` e `perfis.linha_de_shell`. Quem roda a linha dentro da caixa é
o adaptador (2d-5); aqui só se monta. O ID de sessão do Claude é um `uuid4` gerado e
devolvido para o estado; Codex e Antigravity ficam sem ID até o 2d-5.
Uses `perfis.montar_argv` and `perfis.linha_de_shell`. Running the line inside the jail
is the adapter's job (2d-5); here it is only built. Claude's session ID is a generated
`uuid4` handed back to the state; Codex and Antigravity have no ID until 2d-5.
"""
import uuid

# Pendência do 2d-5: o Antigravity precisa do `agent.md` em `pasta_agentes_agy` antes de abrir
# (`perfis.gravar_agente_agy`); o lançador só monta a linha e não conhece essa pasta.
# 2d-5 pending: Antigravity needs `agent.md` in `pasta_agentes_agy` before opening
# (`perfis.gravar_agente_agy`); the launcher only builds the line and does not know that folder.

from roteador import papel, perfis
from roteador.worktree import e_worktree_ligada


def abertura(agente, rodada, prompt, home, pasta_textos, raiz_textos, ai_jail, pasta,
             gerar_sessao=uuid.uuid4):
    """Devolve (linha de shell, id de sessão ou None) / Returns (shell line, session id or None).
    `ai_jail` é o caminho já conferido; `--worktree` entra se `pasta` é worktree ligada (lendo arquivos).
    `ai_jail` is the already checked path; `--worktree` goes in if `pasta` is a linked worktree (by reading files)."""
    sessao = str(gerar_sessao()) if agente.cli == "claude" else None
    contexto = perfis.Contexto(
        issue=rodada.issue, no=rodada.no, tarefa=rodada.tarefa, rodada=rodada.rodada,
        id_sessao=sessao, prompt_inicial=prompt, home=home, pasta_textos=pasta_textos,
    )
    argv = perfis.montar_argv(agente, contexto)
    textos = {}
    if agente.cli != "agy":
        textos = perfis.gravar_texto_do_papel(agente, contexto, papel.texto_do_papel(agente, raiz_textos))
    return perfis.linha_de_shell(argv, textos, ai_jail, e_worktree_ligada(pasta)), sessao
