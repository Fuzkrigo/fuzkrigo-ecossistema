"""Conferência do perfil do ai-jail antes de abrir um agente (briefing 2d-5a, seção 1.3).
Check of the ai-jail profile before opening an agent (briefing 2d-5a, section 1.3).

Sem perfil, o `ai-jail` abre a tela de configuração e a janela trava; com GitHub, SSH ou rede
aberta, cai a regra de segurança do ecossistema. O `ai-jail status --json` não bloqueia sem
terminal e devolve o JSON puro no stdout (sondas 2d-5, S2 e S4).
Without a profile, `ai-jail` opens the configuration screen and the window hangs; with GitHub,
SSH or open network, the ecosystem's security rule falls. `ai-jail status --json` does not block
without a terminal and prints pure JSON on stdout (2d-5 probes, S2 and S4).
"""
import json
import subprocess

from roteador.limpeza import linha_segura

PRAZO_S = 30
VERSAO_DO_ESQUEMA = 1
HARNESS_DO_AI_JAIL = {"agy": "antigravity"}
FECHADOS = ("full_github", "full_ssh", "unrestricted_network")


class PerfilDaCaixa(Exception):
    """O perfil do ai-jail não confere; a mensagem diz o motivo e o comando que o resolve.
    The ai-jail profile does not check out; the message says why and the command that fixes it."""


def _secao(dados, nome, tipo):
    valor = dados.get(nome)
    return valor if isinstance(valor, tipo) else tipo()


def _problema_do_harness(dados, harness):
    for item in _secao(dados, "harnesses", list):
        if isinstance(item, dict) and item.get("name") == harness:
            if item.get("onboarding_complete") is not True:
                return f"o harness {harness} não terminou o onboarding"
            return None
    return f"o harness {harness} não aparece no perfil"


def _motivo(dados, harness):
    """O primeiro problema do JSON, ou None se está tudo certo / The first JSON problem, or None."""
    if not isinstance(dados, dict):
        return "a saída não é um objeto JSON"
    versao = dados.get("schema_version")
    if isinstance(versao, bool) or versao != VERSAO_DO_ESQUEMA:
        return f"schema_version diferente de {VERSAO_DO_ESQUEMA}"
    if _secao(dados, "project", dict).get("profile_present") is not True:
        return "o projeto não tem perfil do ai-jail"
    problema = _problema_do_harness(dados, harness)
    if problema:
        return problema
    if dados.get("blockers") != []:
        return "o ai-jail lista blockers"
    restritos = _secao(_secao(dados, "grants", dict), "restricted", list)
    for grant in FECHADOS:
        if grant not in restritos:
            return f"{grant} não está restrito"
    return None


def _rodar(ai_jail, pasta, cli, executar):
    try:
        processo = executar(
            [str(ai_jail), "status", "--json", "--harness", cli], cwd=pasta,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
            timeout=PRAZO_S, check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"o ai-jail status passou de {PRAZO_S} s"
    except OSError as erro:
        return None, f"não consegui rodar o ai-jail ({linha_segura(erro.strerror or 'erro', 80)})"
    if processo.returncode != 0:
        return None, f"o ai-jail status saiu com código {processo.returncode}"
    try:
        return json.loads(processo.stdout), None
    except ValueError:
        return None, "a saída do ai-jail status não é JSON"


def conferir_perfil(ai_jail, pasta, cli, executar=subprocess.run):
    """Levanta `PerfilDaCaixa` se `pasta` não tem perfil seguro para a `cli`; senão, devolve None.
    Raises `PerfilDaCaixa` if `pasta` has no safe profile for `cli`; otherwise returns None."""
    harness = HARNESS_DO_AI_JAIL.get(cli, cli)
    dados, motivo = _rodar(ai_jail, pasta, cli, executar)
    motivo = motivo or _motivo(dados, harness)
    if motivo:
        raise PerfilDaCaixa(
            f"perfil do ai-jail em {linha_segura(str(pasta), 120)}: {motivo}. "
            f"Rode nessa pasta: ai-jail configure {harness}",
        )
