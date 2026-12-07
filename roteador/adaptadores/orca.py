"""Adaptador Orca (briefing 2d-5b, seção 1.8, "Regras do adaptador Orca" e "Sonda complementar").
Orca adapter (briefing 2d-5b, section 1.8, "Regras do adaptador Orca" and "Sonda complementar").

O roteador fala com o Orca pela CLI dele (`orca ... --json`), sempre como lista de argumentos e com
prazo. A saída é entrada não confiável: tamanho limitado, JSON sem chave repetida nem `NaN`, cada
campo conferido no tipo, e booleano só com `is True`. Nenhum texto de tela sai daqui: o `terminal
show` traz `preview` e `title`, e a mensagem de erro cita só o comando, o campo ou o `error.code`.
The router talks to Orca through its CLI (`orca ... --json`), always as an argument list and with a
timeout. The output is untrusted input: bounded size, JSON with no repeated key nor `NaN`, every
field type-checked, and booleans only with `is True`. No screen text leaves this module: `terminal
show` carries `preview` and `title`, and the error message names only the command, the field or
the `error.code`.

A pasta da issue entra no Orca como `folder` (D2), nunca como repositório git: o Orca rodaria git
fora da caixa. Antes do `repo add`, qualquer `orca.yaml` na pasta barra o registro (D4): o Orca roda
o script desse arquivo no host, fora da caixa. O adaptador nunca esquece pasta no Orca.
The issue folder enters Orca as a `folder` (D2), never as a git repository: Orca would run git
outside the jail. Before `repo add`, any `orca.yaml` in the folder blocks the registration (D4):
Orca runs that file's script on the host, outside the jail. The adapter never forgets a folder.

Erro da CLI: código de saída 1, stderr vazio e, no stdout, `ok: false` com `error.code`. Por isso o
código de saída sozinho não decide: se o stdout for JSON com o campo `ok`, vale o JSON.
CLI error: exit code 1, empty stderr and, on stdout, `ok: false` with `error.code`. So the exit code
alone does not decide: if stdout is JSON with an `ok` field, the JSON wins.
"""
import json
import os
import re
import subprocess
from pathlib import Path

from roteador.adaptadores import AdaptadorErro, comando_da_janela, identificador
from roteador.catalogo import tem_controle
from roteador.leitura import recusar_constante, sem_repeticao
from roteador.limpeza import linha_segura

PRAZO_DO_COMANDO_S = 30
# O `terminal wait` conta o próprio prazo (`--timeout-ms`); o processo ganha uma folga para responder.
# `terminal wait` counts its own timeout (`--timeout-ms`); the process gets slack to answer.
FOLGA_DA_ESPERA_S = 10
LIMITE_DA_SAIDA = 4 * 1024 * 1024
LIMITE_DA_LINHA = 500
LIMITE_DO_CODIGO = 64
LIMITE_DE_LINHAS_DO_PS = 10_000
PREFIXO = "orca:"
PADRAO_DO_HANDLE = re.compile(r"term_[A-Za-z0-9-]{1,64}")
HANDLE_VELHO = "terminal_handle_stale"
PROMPT_BLOQUEADO = "agent_prompt_blocked"
PRAZO_ESGOTADO = "timeout"
CAUSAS = ("exited", "operator_close")
DESCONHECIDO = "desconhecido"
ORCA_YAML = "orca.yaml"
VARIAVEL_DA_CLI = "ORCA_CLI_COMMAND"
WRAPPER = (".orca", "cli", "bin", "orca")


def caminho_da_cli(ambiente, home):
    """O caminho da CLI do Orca: `ORCA_CLI_COMMAND`, se existir, senão `~/.orca/cli/bin/orca`.
    Nunca pelo PATH: o wrapper não está no PATH de um terminal comum. Quem chama passa o caminho
    por `executaveis.resolver` antes de usar.
    The Orca CLI path: `ORCA_CLI_COMMAND`, if set, otherwise `~/.orca/cli/bin/orca`. Never through
    PATH: the wrapper is not on a plain terminal's PATH. The caller runs the path through
    `executaveis.resolver` before using it."""
    valor = ambiente.get(VARIAVEL_DA_CLI)
    if valor:
        if tem_controle(valor) or not Path(valor).is_absolute():
            raise AdaptadorErro(f"{VARIAVEL_DA_CLI} deve ser um caminho absoluto: {linha_segura(valor, 80)!r}")
        return Path(valor)
    padrao = Path(home).joinpath(*WRAPPER)
    if not os.path.lexists(padrao):
        raise AdaptadorErro(
            f"não achei a CLI do Orca ({VARIAVEL_DA_CLI} vazio e {linha_segura(str(padrao), 120)} "
            "não existe); rode numa aba de shell do Orca",
        )
    return padrao


# -- a saída da CLI / the CLI output --

def _campo(objeto, nome, tipo, comando):
    """`objeto[nome]` do `tipo` pedido; booleano não conta como inteiro. A mensagem cita só o campo.
    `objeto[nome]` of the given `tipo`; a boolean does not count as an integer. The message names only the field."""
    valor = objeto.get(nome)
    if isinstance(valor, bool) != (tipo is bool) or not isinstance(valor, tipo):
        raise AdaptadorErro(f"orca {comando}: campo {nome} ausente ou de tipo errado")
    return valor


def _json_ou_none(saida):
    try:
        return json.loads(saida, object_pairs_hook=sem_repeticao, parse_constant=recusar_constante)
    except (ValueError, RecursionError):
        return None


def _interpretar(comando, processo):
    """O objeto JSON do stdout, com o campo `ok`, ou `AdaptadorErro` com o código e o stderr limpo.
    The stdout JSON object, with the `ok` field, or `AdaptadorErro` with the exit code and clean stderr."""
    saida = processo.stdout if isinstance(processo.stdout, str) else ""
    if len(saida.encode("utf-8", "surrogatepass")) > LIMITE_DA_SAIDA:
        motivo = "saída acima de 4 MiB"
    else:
        dados = _json_ou_none(saida)
        if isinstance(dados, dict) and "ok" in dados:
            return dados
        motivo = "saída sem JSON com o campo ok"
    erro = processo.stderr.strip() if isinstance(processo.stderr, str) else ""
    raise AdaptadorErro(
        f"orca {comando}: {motivo} (código {processo.returncode}): {linha_segura(erro or 'stderr vazio', 200)}",
    )


def _codigo_do_erro(dados):
    """O `error.code` se for texto curto sem controle; senão `desconhecido` / The `error.code`, or `desconhecido`."""
    erro = dados.get("error")
    codigo = erro.get("code") if isinstance(erro, dict) else None
    if isinstance(codigo, str) and 0 < len(codigo) <= LIMITE_DO_CODIGO and not tem_controle(codigo):
        return codigo
    return DESCONHECIDO


def _sem_erro(comando, codigo):
    if codigo is not None:
        raise AdaptadorErro(f"orca {comando}: {codigo}")


# -- a pasta da issue / the issue folder --

def _procurar(linhas, pasta):
    """A linha do `worktree ps` com `path` igual à pasta; mais de uma é erro, nenhuma é None.
    Linha sem `path` de texto é ignorada: o `ps` lista espaços de outros projetos e ambientes, e
    uma linha alheia não pode derrubar a abertura (decisão de 07/12).
    The `worktree ps` row whose `path` equals the folder; more than one is an error, none is None.
    A row without a text `path` is ignored: the `ps` lists workspaces of other projects and
    environments, and a foreign row must not bring the opening down (decision of Dec 7)."""
    alvo, achadas = str(pasta), []
    for linha in linhas:
        if not isinstance(linha, dict):
            raise AdaptadorErro("orca worktree ps: linha que não é objeto")
        caminho = linha.get("path")
        if isinstance(caminho, str) and caminho == alvo:
            achadas.append(linha)
    if len(achadas) > 1:
        raise AdaptadorErro("orca worktree ps: mais de uma linha com o caminho da pasta")
    return achadas[0] if achadas else None


def _seletor(linha, pasta):
    """O `address.worktree` da linha, copiado como veio, depois de conferido; nunca montado.
    The row's `address.worktree`, copied as it came, after being checked; never built."""
    endereco = linha.get("address")
    seletor = endereco.get("worktree") if isinstance(endereco, dict) else None
    if (not isinstance(seletor, str) or tem_controle(seletor) or not seletor.startswith("id:")
            or not seletor.endswith(f"::{pasta}")):
        raise AdaptadorErro("orca worktree ps: address.worktree nulo ou fora da regra id:<repo>::<pasta>")
    return seletor


def _recusar_orca_yaml(pasta):
    """D4: qualquer coisa chamada `orca.yaml` (arquivo, pasta, link, até quebrado) barra o registro.
    D4: anything named `orca.yaml` (file, folder, link, even broken) blocks the registration."""
    caminho = Path(pasta) / ORCA_YAML
    try:
        os.lstat(caminho)
    except FileNotFoundError:
        return
    except OSError as erro:
        raise AdaptadorErro(
            f"não consegui conferir {linha_segura(str(caminho), 120)} ({linha_segura(erro.strerror or 'erro', 60)})",
        ) from erro
    raise AdaptadorErro(
        f"{linha_segura(str(caminho), 120)} existe: o Orca o rodaria fora da caixa; "
        "tire-o antes de registrar a pasta",
    )


class AdaptadorOrca:
    def __init__(self, orca, executar=subprocess.run):
        self._orca = str(orca)
        self._executar = executar

    # -- infraestrutura / plumbing --

    def _rodar(self, comando, argv, prazo_s):
        try:
            return self._executar(
                argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                timeout=prazo_s, check=False,
            )
        except subprocess.TimeoutExpired as erro:
            raise AdaptadorErro(f"orca {comando} passou de {prazo_s:g} s") from erro
        except UnicodeDecodeError as erro:
            raise AdaptadorErro(f"orca {comando}: a saída não é UTF-8") from erro
        except OSError as erro:
            raise AdaptadorErro(
                f"não consegui rodar o orca {comando} ({linha_segura(erro.strerror or erro.__class__.__name__, 80)})",
            ) from erro

    def _chamar(self, *args, prazo_s=PRAZO_DO_COMANDO_S):
        """`(result, None)` no sucesso (`ok is True` e código 0) ou `(None, error.code)` no erro da CLI.
        `(result, None)` on success (`ok is True` and exit code 0) or `(None, error.code)` on a CLI error."""
        comando = " ".join(args[:2])
        processo = self._rodar(comando, [self._orca, *args, "--json"], prazo_s)
        dados = _interpretar(comando, processo)
        if dados["ok"] is True and processo.returncode == 0:
            return _campo(dados, "result", dict, comando), None
        if dados["ok"] is False:
            return None, _codigo_do_erro(dados)
        raise AdaptadorErro(f"orca {comando}: campo ok fora do formato (código {processo.returncode})")

    def _exigir(self, *args):
        resultado, codigo = self._chamar(*args)
        _sem_erro(" ".join(args[:2]), codigo)
        return resultado

    @staticmethod
    def _handle(ident):
        """O `term_...` do identificador `orca:term_...`; outro formato é erro antes de chamar a CLI.
        The `term_...` of identifier `orca:term_...`; any other format is an error before calling the CLI."""
        handle = ident[len(PREFIXO):] if isinstance(ident, str) and ident.startswith(PREFIXO) else None
        if handle is None or not PADRAO_DO_HANDLE.fullmatch(handle):
            raise AdaptadorErro(f"identificador fora do formato orca:term_...: {linha_segura(str(ident), 40)!r}")
        return handle

    def _linhas_do_ps(self):
        """As linhas do `worktree ps`, repetido com `--limit <totalCount>` se vier truncado.
        The `worktree ps` rows, repeated with `--limit <totalCount>` if it comes truncated."""
        resultado = self._exigir("worktree", "ps")
        total = _campo(resultado, "totalCount", int, "worktree ps")
        if _campo(resultado, "truncated", bool, "worktree ps"):
            if not 1 <= total <= LIMITE_DE_LINHAS_DO_PS:
                raise AdaptadorErro(f"orca worktree ps: totalCount fora de 1 a {LIMITE_DE_LINHAS_DO_PS}")
            resultado = self._exigir("worktree", "ps", "--limit", str(total))
            if _campo(resultado, "truncated", bool, "worktree ps"):
                raise AdaptadorErro("orca worktree ps: a lista continua truncada com --limit")
        return _campo(resultado, "worktrees", list, "worktree ps")

    def _seletor_da_pasta(self, pasta):
        """O seletor da pasta no Orca, registrando-a como `folder` se faltar (D2 e D4).
        The folder's selector in Orca, registering it as a `folder` if missing (D2 and D4)."""
        linha = _procurar(self._linhas_do_ps(), pasta)
        if linha is None:
            _recusar_orca_yaml(pasta)
            self._exigir("repo", "add", "--path", str(pasta), "--kind", "folder")
            linha = _procurar(self._linhas_do_ps(), pasta)
            if linha is None:
                raise AdaptadorErro("orca repo add: a pasta não apareceu no worktree ps")
        return _seletor(linha, pasta)

    def _mostrar(self, ident):
        """O `result.terminal` do `terminal show`, ou None com handle velho.
        The `terminal show` `result.terminal`, or None with a stale handle."""
        resultado, codigo = self._chamar("terminal", "show", "--terminal", self._handle(ident))
        if codigo == HANDLE_VELHO:
            return None
        _sem_erro("terminal show", codigo)
        return _campo(resultado, "terminal", dict, "terminal show")

    # -- o contrato do Adaptador / the Adaptador contract --

    def abrir(self, titulo, pasta, linha):
        """Abre um terminal na pasta da issue (registrada como `folder` se faltar); devolve `orca:<handle>`.
        Opens a terminal in the issue folder (registered as a `folder` if missing); returns `orca:<handle>`."""
        titulo = identificador("titulo", titulo)
        comando = comando_da_janela(pasta, linha)
        seletor = self._seletor_da_pasta(pasta)
        resultado = self._exigir("terminal", "create", "--worktree", seletor, "--title", titulo,
                                 "--command", comando)
        terminal = _campo(resultado, "terminal", dict, "terminal create")
        handle = _campo(terminal, "handle", str, "terminal create")
        if not PADRAO_DO_HANDLE.fullmatch(handle):
            raise AdaptadorErro("orca terminal create: handle fora do padrão term_[A-Za-z0-9-]{1,64}")
        return PREFIXO + handle

    def pronto(self, ident, timeout_s):
        """True só com `satisfied` e `status: running` no `terminal wait --for tui-idle`. Prazo esgotado
        (`error.code` "timeout", sonda complementar, item 7) e handle velho são False.
        True only with `satisfied` and `status: running` in `terminal wait --for tui-idle`. A spent
        timeout (`error.code` "timeout") and a stale handle are False."""
        handle = self._handle(ident)
        resultado, codigo = self._chamar(
            "terminal", "wait", "--terminal", handle, "--for", "tui-idle",
            "--timeout-ms", str(max(1, int(timeout_s * 1000))), prazo_s=max(0, timeout_s) + FOLGA_DA_ESPERA_S,
        )
        if codigo in (PRAZO_ESGOTADO, HANDLE_VELHO):
            return False
        _sem_erro("terminal wait", codigo)
        espera = _campo(resultado, "wait", dict, "terminal wait")
        satisfeita = _campo(espera, "satisfied", bool, "terminal wait")
        return satisfeita is True and _campo(espera, "status", str, "terminal wait") == "running"

    def digitar(self, ident, linha):
        """Manda o texto com `--enter`, num só `send`: nunca um Enter sem texto (a sugestão cinza do
        Claude Code seria enviada). False com `agent_prompt_blocked` (menu na tela) ou handle velho.
        Sends the text with `--enter`, in a single `send`: never an Enter without text (Claude
        Code's grey suggestion would be sent). False with `agent_prompt_blocked` or a stale handle."""
        handle = self._handle(ident)
        # Linha que começa com "-" seria lida pela CLI como opção / A line starting with "-" would be read as an option.
        if (not isinstance(linha, str) or not linha or len(linha) > LIMITE_DA_LINHA or tem_controle(linha)
                or linha.startswith("-")):
            raise AdaptadorErro(f"a linha deve ter de 1 a {LIMITE_DA_LINHA} caracteres, sem controle e sem - no início")
        resultado, codigo = self._chamar("terminal", "send", "--terminal", handle, "--text", linha, "--enter")
        if codigo in (PROMPT_BLOQUEADO, HANDLE_VELHO):
            return False
        _sem_erro("terminal send", codigo)
        envio = _campo(resultado, "send", dict, "terminal send")
        return _campo(envio, "accepted", bool, "terminal send") is True

    def vivo(self, ident):
        """Vivo só com `connected: true` e sem `exitCause`; handle velho é morto.
        Alive only with `connected: true` and no `exitCause`; a stale handle is dead."""
        terminal = self._mostrar(ident)
        if terminal is None:
            return False
        conectado = _campo(terminal, "connected", bool, "terminal show")
        return conectado is True and terminal.get("exitCause") is None

    def causa_da_saida(self, ident):
        """`exited` ou `operator_close` do `exitCause.kind`; qualquer outra coisa é `desconhecido`.
        `exited` or `operator_close` from `exitCause.kind`; anything else is `desconhecido`."""
        terminal = self._mostrar(ident)
        causa = terminal.get("exitCause") if terminal is not None else None
        tipo = causa.get("kind") if isinstance(causa, dict) else None
        return tipo if isinstance(tipo, str) and tipo in CAUSAS else DESCONHECIDO

    def fechar(self, ident):
        """Fecha a aba inteira (`--tab`, uma por janela); handle velho é janela já fechada. O
        `ptyKilled` vem sempre true (S6) e não é usado.
        Closes the whole tab (`--tab`, one per window); a stale handle is an already closed window.
        `ptyKilled` always comes true (S6) and is not used."""
        _, codigo = self._chamar("terminal", "close", "--terminal", self._handle(ident), "--tab")
        if codigo == HANDLE_VELHO:
            return
        _sem_erro("terminal close", codigo)
