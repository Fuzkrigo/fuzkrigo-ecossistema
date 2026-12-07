"""A CLI do Orca falsa dos testes do adaptador Orca (briefing 2d-5b, seção 1.8 e "Sonda complementar").
The fake Orca CLI for the Orca adapter tests (briefing 2d-5b, section 1.8 and "Sonda complementar").

As respostas copiam o formato das sondas S6, S7 e da sonda complementar (`sondas-2d-5.txt`), com
ids e textos fictícios. Erro da CLI: código de saída 1, stderr vazio e, no stdout, `ok: false` com
`error.code`. O `agent_prompt_blocked` não tem amostra real: usa o mesmo formato de erro.
The answers copy the format of probes S6, S7 and the complementary probe (`sondas-2d-5.txt`), with
fictitious ids and texts. CLI error: exit code 1, empty stderr and, on stdout, `ok: false` with
`error.code`. `agent_prompt_blocked` has no real sample: it uses the same error format.
"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from roteador.adaptadores.orca import AdaptadorOrca

ORCA = Path("/opt/fake/orca/cli/bin/orca")
LINHA = "'/x/ai-jail' --no-save-config -- claude 'prompt'"
TITULO = "42-spec-analista-spec"
RUNTIME = "rt-ficticio-0000"
PEDIDO = "pedido-ficticio-0000"
HANDLE_VELHO = "terminal_handle_stale"
PROMPT_BLOQUEADO = "agent_prompt_blocked"


def envelope(resultado):
    """A resposta de sucesso / The success answer."""
    return {"id": PEDIDO, "ok": True, "result": resultado, "_meta": {"runtimeId": RUNTIME}}


def erro_da_cli(codigo, **dados):
    """A resposta de erro, como a sonda complementar mostrou / The error answer, as the complementary probe showed."""
    return {
        "id": PEDIDO, "ok": False,
        "error": {"code": codigo, "message": codigo, "data": {"nextSteps": ["passo fictício"], **dados}},
        "_meta": {"runtimeId": RUNTIME},
    }


def erro_de_prazo():
    """O `terminal wait` com o prazo esgotado (sonda complementar, item 7): código 1 e `ok: false`
    com `error.code` "timeout", sem `data`.
    `terminal wait` with the timeout spent (complementary probe, item 7): exit code 1 and
    `ok: false` with `error.code` "timeout", no `data`."""
    return {"id": PEDIDO, "ok": False, "error": {"code": "timeout", "message": "timeout"},
            "_meta": {"runtimeId": RUNTIME}}


def linha_do_ps(caminho, repo_id):
    """Uma linha de `worktree ps --json` (S6): pasta com `.git` aparece como `git` / A `worktree ps` row."""
    caminho = str(caminho)
    return {
        "workspaceKind": "git", "worktreeId": f"{repo_id}::{caminho}", "repoId": repo_id,
        "hostId": "local", "terminalPlatform": "linux", "repo": Path(caminho).name, "path": caminho,
        "branch": "", "isArchived": False, "isMainWorktree": True, "displayName": Path(caminho).name,
        "liveTerminalCount": 0, "agents": [],
        "address": {
            "environment": "local", "worktree": f"id:{repo_id}::{caminho}",
            "line": f"--environment local --worktree id:{repo_id}::{caminho}",
        },
    }


def _opcao(argv, nome):
    return argv[argv.index(nome) + 1] if nome in argv else None


class OrcaFalsa:
    """O `executar` falso: guarda cada chamada e responde como a CLI do Orca.
    `respostas` troca a resposta de um comando (`"terminal show"`): uma terna `(código, stdout,
    stderr)` (stdout dict vira JSON), uma exceção, uma função do argv ou uma lista delas, gasta
    uma por chamada (a última fica). Handle em `esperas_esgotadas` tem o `wait` com prazo esgotado.
    The fake `executar`: stores each call and answers like the Orca CLI. `respostas` replaces
    a command's answer: a `(code, stdout, stderr)` triple (a dict stdout becomes JSON), an
    exception, a function of argv or a list of those, used one per call (the last one stays)."""

    def __init__(self, pagina=50):
        self.chamadas = []
        self.linhas = []
        self.pagina = pagina
        self.terminais = {}
        self.respostas = {}
        self.esperas_esgotadas = set()

    def __call__(self, argv, **opcoes):
        self.chamadas.append((list(argv), dict(opcoes)))
        comando = " ".join(argv[1:3])
        resposta = self.respostas.get(comando)
        if isinstance(resposta, list):
            resposta = resposta.pop(0) if len(resposta) > 1 else resposta[0]
        if resposta is None:
            resposta = getattr(self, "_" + comando.replace(" ", "_"))(argv)
        elif callable(resposta) and not isinstance(resposta, BaseException):
            resposta = resposta(argv)
        if isinstance(resposta, BaseException):
            raise resposta
        codigo, saida, erro = resposta
        if not isinstance(saida, str):
            saida = json.dumps(saida)
        return subprocess.CompletedProcess(argv, codigo, saida, erro)

    def comandos(self):
        """Só o que vem depois do programa / Only what comes after the program."""
        return [argv[1:] for argv, _ in self.chamadas]

    def registrar(self, caminho, repo_id=None):
        self.linhas.append(linha_do_ps(caminho, repo_id or f"repo-ficticio-{len(self.linhas) + 1}"))

    # -- as respostas padrão / the default answers --

    def _velho(self, argv, **dados):
        return 1, erro_da_cli(HANDLE_VELHO, **dados), ""

    def _worktree_ps(self, argv):
        limite = int(_opcao(argv, "--limit") or self.pagina)
        pagina = self.linhas[:limite]
        return 0, envelope({
            "worktrees": pagina, "hostScope": {"hostIds": ["local"], "omittedHostIds": []},
            "totalCount": len(self.linhas), "truncated": len(pagina) < len(self.linhas),
            "installationId": "inst-ficticia",
        }), ""

    def _repo_add(self, argv):
        caminho = _opcao(argv, "--path")
        self.registrar(caminho)
        repo_id = self.linhas[-1]["repoId"]
        return 0, envelope({"repo": {
            "id": repo_id, "path": caminho, "displayName": Path(caminho).name, "kind": "folder",
            "hookSettings": {"mode": "auto", "scripts": {"setup": "", "archive": ""}},
        }}), ""

    def _terminal_create(self, argv):
        handle = f"term_{len(self.terminais) + 1:08d}-aaaa-bbbb-cccc-dddddddddddd"
        self.terminais[handle] = {"connected": True, "exitCause": None}
        return 0, envelope({"terminal": {
            "processId": 1234, "handle": handle, "tabId": "tab-ficticia", "title": _opcao(argv, "--title"),
            "executionHostId": "local", "hostPlatform": "linux", "surface": "background",
        }}), ""

    def _terminal_wait(self, argv):
        handle = _opcao(argv, "--terminal")
        if handle not in self.terminais:
            return self._velho(argv)
        if handle in self.esperas_esgotadas:
            return 1, erro_de_prazo(), ""
        return 0, envelope({"wait": {
            "handle": handle, "condition": "tui-idle", "satisfied": True, "status": "running", "exitCode": None,
        }}), ""

    def _terminal_send(self, argv):
        handle = _opcao(argv, "--terminal")
        if handle not in self.terminais:
            return self._velho(argv, effectsApplied=False)
        return 0, envelope({
            "send": {
                "handle": handle, "accepted": True, "bytesWritten": len(_opcao(argv, "--text")),
                "prompt": {"stages": ["input_accepted"], "provider": "unsupported", "observation": "unsupported"},
            },
            "warnings": ["input was accepted, but this provider cannot report delivery."],
        }), ""

    def _terminal_show(self, argv):
        handle = _opcao(argv, "--terminal")
        if handle not in self.terminais:
            return self._velho(argv)
        estado = self.terminais[handle]
        terminal = {
            "handle": handle, "title": "título fictício", "connected": estado["connected"],
            "writable": estado["connected"], "preview": "tela fictícia", "agentWait": None,
        }
        if estado["exitCause"] is not None:
            terminal["exitCause"] = estado["exitCause"]
        return 0, envelope({"terminal": terminal}), ""

    def _terminal_close(self, argv):
        handle = _opcao(argv, "--terminal")
        if handle not in self.terminais:
            return self._velho(argv)
        self.terminais[handle] = {"connected": False, "exitCause": {"kind": "operator_close"}}
        return 0, envelope({"close": {"handle": handle, "tabId": "tab-ficticia", "ptyKilled": True}}), ""


# Uma CLI falsa que roda como processo de verdade (`[sys.executable, script, ...]`): prova o caminho
# do `subprocess.run` com código de saída 1 e JSON no stdout. Só conhece `terminal show` e `close`.
# A fake CLI that runs as a real process: proves the `subprocess.run` path with exit code 1 and JSON
# on stdout. It only knows `terminal show` and `close`.
SCRIPT_DA_CLI = '''
import json, sys
argv = sys.argv[1:]
handle = argv[argv.index("--terminal") + 1]
meta = {"runtimeId": "rt-ficticio-0000"}
if handle.startswith("term_velho"):
    print(json.dumps({"id": "p", "ok": False, "error": {"code": "terminal_handle_stale",
                      "message": "terminal_handle_stale", "data": {"nextSteps": ["x"]}}, "_meta": meta}))
    sys.exit(1)
if argv[:2] == ["terminal", "show"]:
    resultado = {"terminal": {"handle": handle, "connected": True, "writable": True, "preview": "tela"}}
else:
    resultado = {"close": {"handle": handle, "ptyKilled": True}}
print(json.dumps({"id": "p", "ok": True, "result": resultado, "_meta": meta}))
'''


class BaseOrca(unittest.TestCase):
    """Uma pasta temporária, a CLI falsa e o adaptador / A temporary folder, the fake CLI and the adapter."""

    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.pasta = self.base / "issue 42"
        self.pasta.mkdir()
        self.cli = OrcaFalsa()
        self.adaptador = AdaptadorOrca(ORCA, executar=self.cli)

    def abrir(self):
        return self.adaptador.abrir(TITULO, self.pasta, LINHA)

    def handle(self, ident):
        return ident.removeprefix("orca:")

    def nomes(self):
        return [" ".join(argv[1:3]) for argv, _ in self.cli.chamadas]

    def responder(self, comando, *respostas):
        self.cli.respostas[comando] = list(respostas)
