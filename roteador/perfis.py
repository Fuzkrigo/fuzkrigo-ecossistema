"""Monta a linha de comando de cada agente nas três CLIs.
Builds each agent's command line on the three CLIs.

O texto do papel nunca entra literal na linha: o argv leva um marcador, e a linha
de shell o troca por "$(cat <arquivo>)". O shell do terminal, fora da caixa, lê o
arquivo antes de chamar o _jail; a linha fica curta, de uma linha só, e o conteúdo
vindo de agente nunca é digitado (I6).
The role text never goes literally into the line: argv carries a marker, and the
shell line swaps it for "$(cat <file>)". The terminal's shell, outside the jail,
reads the file before calling _jail; the line stays short, a single line, and
content coming from an agent is never typed (I6).
"""
import contextlib
import hashlib
import json
import os
import re
import shlex
import tempfile
from dataclasses import dataclass
from pathlib import Path

from roteador import escrita, papel
from roteador.catalogo import tem_controle

# \x1f nunca passa pela validação do prompt, então o marcador não colide com ele.
# \x1f never passes the prompt validation, so the marker cannot collide with it.
MARCADOR_PAPEL = "\x1fPAPEL\x1f"
ARGUMENTO_DO_CODEX = "developer_instructions="
DESCRICAO_DO_AGENTE_AGY = "Agente do grafo da Orquestracao v2. Nao delegar."
# MAX_ARG_STRLEN do Linux: um argumento único tem de ficar abaixo disso, em bytes.
# Linux MAX_ARG_STRLEN: a single argument must stay below this, in bytes.
LIMITE_DE_ARGUMENTO = 131_072

PADRAO_DE_IDENTIFICADOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,31}")
PADRAO_DE_TAREFA = re.compile(r"T-[0-9]{3,}")
PADRAO_DE_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
)
TAMANHO_MAXIMO_DO_PROMPT = 500

GIT_NEGADO = tuple(
    f"Bash(git {comando} *)"
    for comando in ("push", "commit", "merge", "rebase", "reset", "checkout", "switch", "branch")
)
SERVIDORES_MCP = {"linear": {"serverUrl": "https://mcp.linear.app/*"}}
# Só a checagem de estilo (D3): a de planejamento pergunta em vez de bloquear.
# Only the style check (D3): the planning check asks instead of blocking.
HOOK_DE_ESTILO = {
    "type": "command",
    "command": (
        'bash "$HOME/.claude/hooks/run-python.sh" '
        '"$HOME/.claude/hooks/check_style_prohibitions.py"'
    ),
    "shell": "bash",
    "timeout": 10,
    "statusMessage": "Checando proibicoes de estilo (iniciar-projeto)...",
}


class PerfilInvalido(ValueError):
    """Contexto, argumento ou agente fora da regra / Context, argument or agent out of the rule."""


def _erro_de_contexto(campo, motivo):
    return PerfilInvalido(f"contexto: campo '{campo}': {motivo}")


def _casa(campo, valor, padrao):
    if not isinstance(valor, str) or not padrao.fullmatch(valor):
        raise _erro_de_contexto(campo, f"{valor!r} não casa {padrao.pattern}")


def _caminho_absoluto(campo, valor):
    if not isinstance(valor, Path) or not valor.is_absolute() or tem_controle(str(valor)):
        raise _erro_de_contexto(campo, "deve ser um Path absoluto, sem caractere de controle")


def _prompt(valor):
    if not isinstance(valor, str) or not 1 <= len(valor) <= TAMANHO_MAXIMO_DO_PROMPT:
        raise _erro_de_contexto("prompt_inicial", f"deve ter de 1 a {TAMANHO_MAXIMO_DO_PROMPT} caracteres")
    if tem_controle(valor):
        raise _erro_de_contexto("prompt_inicial", "deve ser uma linha, sem caractere de controle")


@dataclass(frozen=True)
class Contexto:
    """O que muda a cada abertura de agente; todo campo é validado ao criar.
    What changes on each agent opening; every field is validated on creation."""

    issue: str
    no: str
    tarefa: str | None
    rodada: int
    id_sessao: str | None
    prompt_inicial: str
    home: Path
    pasta_textos: Path

    def __post_init__(self):
        _casa("issue", self.issue, PADRAO_DE_IDENTIFICADOR)
        _casa("no", self.no, PADRAO_DE_IDENTIFICADOR)
        if self.tarefa is not None:
            _casa("tarefa", self.tarefa, PADRAO_DE_TAREFA)
        if (not isinstance(self.rodada, int) or isinstance(self.rodada, bool)
                or not 1 <= self.rodada <= 99):
            raise _erro_de_contexto("rodada", f"{self.rodada!r} deve ser um inteiro de 1 a 99")
        if self.id_sessao is not None:
            _casa("id_sessao", self.id_sessao, PADRAO_DE_UUID)
        _prompt(self.prompt_inicial)
        _caminho_absoluto("home", self.home)
        _caminho_absoluto("pasta_textos", self.pasta_textos)


def _configuracao_do_claude(agente, contexto):
    """O JSON do --settings do papel / The role's --settings JSON."""
    configuracao = {
        "claudeMdExcludes": [f"{contexto.home.as_posix()}/.claude/CLAUDE.md"],
        "permissions": {"deny": list(GIT_NEGADO)},
        # O roteador digita nas janelas: a sugestão cinza de próximo prompt não pode virar prompt
        # enviado sem querer. Pela chave, e não pela variável de ambiente, que exigiria `--env` no ai-jail.
        # The router types into the windows: the grey next-prompt suggestion must not become a prompt
        # sent by accident. Through the key, not the env var, which would need `--env` on ai-jail.
        "promptSuggestionEnabled": False,
    }
    if agente.mcp:
        configuracao["allowedMcpServers"] = [SERVIDORES_MCP[nome] for nome in agente.mcp]
    else:
        configuracao["disableClaudeAiConnectors"] = True
    if {"Write", "Edit"} & set(agente.ferramentas):
        configuracao["hooks"] = {"PreToolUse": [{"matcher": "Write|Edit", "hooks": [HOOK_DE_ESTILO]}]}
    return configuracao


def _argv_do_claude(agente, contexto):
    # Nenhuma opção de lista (--tools, --disallowedTools) fica colada ao prompt final.
    # No list option (--tools, --disallowedTools) sits right before the final prompt.
    argv = [
        "claude",
        "--settings", json.dumps(_configuracao_do_claude(agente, contexto), separators=(",", ":")),
        "--setting-sources", "project,local",
        "--tools", ",".join(agente.ferramentas),
    ]
    if not agente.mcp:
        argv += ["--disallowedTools", "mcp__*"]
    argv += [
        "--model", agente.modelo, "--effort", agente.esforco,
        "--permission-mode", "auto",
        "--session-id", contexto.id_sessao,
        "--append-system-prompt", MARCADOR_PAPEL,
        contexto.prompt_inicial,
    ]
    return argv


def _argv_do_codex(agente, contexto):
    return [
        "codex", "-s", "danger-full-access", "--ask-for-approval", "never",
        "-m", agente.modelo, "-c", f"model_reasoning_effort={agente.esforco}",
        "-c", 'web_search="disabled"',
        "-c", ARGUMENTO_DO_CODEX + MARCADOR_PAPEL,
        contexto.prompt_inicial,
    ]


def _argv_do_antigravity(agente, contexto):
    return [
        "agy", "--agent", f"fuzkrigo-{agente.chave}", "--model", agente.modelo,
        "--dangerously-skip-permissions", "-i", contexto.prompt_inicial,
    ]


_MONTADORES = {"claude": _argv_do_claude, "codex": _argv_do_codex, "agy": _argv_do_antigravity}


def montar_argv(agente, contexto):
    """Argumentos depois de `ai-jail ... --`, com o marcador no lugar do texto do papel.
    Arguments after `ai-jail ... --`, with the marker in place of the role text."""
    if not isinstance(contexto, Contexto):
        raise PerfilInvalido("o contexto deve ser um perfis.Contexto")
    if agente.cli == "claude" and contexto.id_sessao is None:
        raise _erro_de_contexto("id_sessao", "o Claude precisa de um id de sessão (UUID)")
    if agente.cli != "claude" and contexto.id_sessao is not None:
        raise _erro_de_contexto("id_sessao", "só o Claude recebe id de sessão")
    return _MONTADORES[agente.cli](agente, contexto)


def _com_marcador(item, textos):
    """Troca o marcador de um argumento por "$(cat 'arquivo')", quoting o resto.
    Swaps an argument's marker for "$(cat 'file')", quoting the rest."""
    prefixo, _, sufixo = item.partition(MARCADOR_PAPEL)
    caminho = textos.get(MARCADOR_PAPEL)
    if caminho is None or MARCADOR_PAPEL in sufixo:
        raise PerfilInvalido("o argumento leva o marcador do papel sem um arquivo de texto")
    leitura = f'"$(cat {shlex.quote(Path(caminho).as_posix())})"'
    return (shlex.quote(prefixo) if prefixo else "") + leitura + (shlex.quote(sufixo) if sufixo else "")


def linha_de_shell(argv, textos, ai_jail, worktree):
    """A linha que o terminal recebe: uma linha só, sem caractere de controle.
    Chama o `ai-jail` pelo caminho absoluto (sem a `_jail` do ~/.bashrc, que o shell do tmux não lê
    e que o do Orca lê junto com alias e função); `--no-save-config` impede a abertura de gravar perfil.
    The line the terminal receives: a single line, without control characters. It calls `ai-jail` by
    absolute path (no `_jail` from ~/.bashrc, which tmux's shell does not read and Orca's reads along
    with aliases and functions); `--no-save-config` stops the opening from saving a profile."""
    partes = [
        _com_marcador(item, textos) if MARCADOR_PAPEL in item else shlex.quote(item)
        for item in argv
    ]
    abertura = [shlex.quote(Path(ai_jail).as_posix()), "--no-save-config"]
    if worktree:
        abertura.append("--worktree")
    linha = " ".join([*abertura, "--", *partes])
    if tem_controle(linha):
        raise PerfilInvalido("a linha de shell teria quebra de linha ou caractere de controle")
    return linha


def _escapa_toml(caractere):
    if caractere in '\\"':
        return "\\" + caractere
    codigo = ord(caractere)
    if codigo < 0x20 or 0x7F <= codigo < 0xA0:
        return f"\\u{codigo:04X}"
    return caractere


def string_toml(texto):
    """String básica de TOML; controles viram \\uXXXX e o resto do Unicode fica literal.
    TOML basic string; controls become \\uXXXX and the rest of Unicode stays literal.
    Não usar json.dumps: ele escreve emoji como par substituto, que o TOML recusa.
    Do not use json.dumps: it writes emoji as a surrogate pair, which TOML refuses."""
    return '"' + "".join(_escapa_toml(c) for c in texto) + '"'


def texto_para_arquivo(agente, texto):
    """O que vai no arquivo que o shell lê: o texto (Claude) ou a string TOML (Codex).
    What goes in the file the shell reads: the text (Claude) or the TOML string (Codex)."""
    if agente.cli == "claude":
        return texto
    if agente.cli == "codex":
        return string_toml(texto)
    raise PerfilInvalido(f"agente '{agente.chave}': o Antigravity não usa arquivo de texto")


def _gravar_atomico(caminho, dados):
    """Arquivo temporário na mesma pasta e os.replace; devolve o sha256.
    Temporary file in the same folder and os.replace; returns the sha256."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    descritor, temporario = tempfile.mkstemp(dir=caminho.parent, prefix=".tmp-")
    try:
        with os.fdopen(descritor, "wb") as arquivo:
            arquivo.write(dados)
        os.replace(temporario, caminho)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporario)
        raise
    return hashlib.sha256(dados).hexdigest()


def _nome_do_arquivo_de_texto(agente, contexto):
    tarefa = f"-{contexto.tarefa}" if contexto.tarefa else ""
    return f"papel-{contexto.issue}-{contexto.no}-{agente.chave}{tarefa}-r{contexto.rodada}.txt"


def gravar_texto_do_papel(agente, contexto, texto):
    """Grava o texto do papel em pasta_textos; devolve {marcador: caminho}.
    Writes the role text to pasta_textos; returns {marker: path}."""
    if agente.cli == "agy":
        return {}
    dados = texto_para_arquivo(agente, texto).encode("utf-8")
    prefixo = len(ARGUMENTO_DO_CODEX) if agente.cli == "codex" else 0
    if prefixo + len(dados) >= LIMITE_DE_ARGUMENTO:
        raise PerfilInvalido(
            f"agente '{agente.chave}': o argumento do papel tem {prefixo + len(dados)} bytes, "
            f"acima do limite de {LIMITE_DE_ARGUMENTO}",
        )
    caminho = contexto.pasta_textos / _nome_do_arquivo_de_texto(agente, contexto)
    _gravar_atomico(caminho, dados)
    return {MARCADOR_PAPEL: caminho}


def arquivo_de_agente_agy(agente, raiz):
    """Conteúdo do agent.md: cabeçalho YAML escrito à mão e o texto do papel no corpo.
    agent.md content: hand-written YAML header and the role text as the body."""
    if agente.cli != "agy":
        raise PerfilInvalido(f"agente '{agente.chave}': só o Antigravity tem agent.md")
    ferramentas = "".join(f"  - {nome}\n" for nome in agente.ferramentas)
    cabecalho = (
        "---\n"
        f"name: fuzkrigo-{agente.chave}\n"
        f"description: {DESCRICAO_DO_AGENTE_AGY}\n"
        + (f"tools:\n{ferramentas}" if ferramentas else "tools: []\n")
        + "mcpServers: []\nmainAgent: true\nsubagent: false\n---\n"
    )
    return cabecalho + papel.texto_do_papel(agente, raiz) + "\n"


def partes_do_agente_agy(agente):
    """Os componentes do `agent.md` do agente, a partir da home / The agent's `agent.md` components, from home."""
    if agente.cli != "agy":
        raise PerfilInvalido(f"agente '{agente.chave}': só o Antigravity tem agent.md")
    return (".gemini", "config", "agents", f"fuzkrigo-{agente.chave}", "agent.md")


def gravar_agente_agy(agente, raiz, home):
    """Grava `home/.gemini/config/agents/fuzkrigo-<chave>/agent.md` sem seguir link e devolve o sha256.
    `~/.gemini` é pasta que a caixa grava: a descida a partir da home recusa link em qualquer componente.
    Writes `home/.gemini/config/agents/fuzkrigo-<key>/agent.md` without following links and returns the sha256.
    `~/.gemini` is a folder the jail writes to: the descent from home refuses a link in any component."""
    dados = arquivo_de_agente_agy(agente, raiz).encode("utf-8")
    escrita.gravar_bytes(home, partes_do_agente_agy(agente), dados)
    return hashlib.sha256(dados).hexdigest()
