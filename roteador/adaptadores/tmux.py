"""Adaptador tmux (briefing 2d-5a, seção 1.6).
tmux adapter (briefing 2d-5a, section 1.6).

Um servidor tmux só do roteador (`-L <socket>`), nunca o servidor de sempre do usuário, com um
`tmux.conf` próprio que desliga o que um agente poderia usar para falar com o terminal real:
título da janela e área de transferência (OSC 52). Todo comando roda como lista de argumentos,
nunca por shell. Nenhum texto de tela (`capture-pane`) vai para o estado, o log ou os eventos:
a tela do Antigravity mostra o e-mail da conta, e `pronto` compara só em memória.
A tmux server of the router's own (`-L <socket>`), never the user's usual server, with its own
`tmux.conf` that turns off what an agent could use to talk to the real terminal: window title and
clipboard (OSC 52). Every command runs as an argument list, never through a shell. No screen text
(`capture-pane`) goes into the state, the log or the events: Antigravity's screen shows the
account e-mail, and `pronto` compares only in memory.

Para assistir: `tmux -L fuzkrigo-roteador attach -t <repo>-<issue>`.
To watch: `tmux -L fuzkrigo-roteador attach -t <repo>-<issue>`.
"""
import re
import subprocess
from pathlib import Path

from roteador.adaptadores import AdaptadorErro, comando_da_janela, identificador
from roteador.catalogo import tem_controle
from roteador.limpeza import linha_segura

SOCKET_PADRAO = "fuzkrigo-roteador"
PRAZO_DO_COMANDO_S = 30
PAUSA_ANTES_DO_ENTER_S = 0.3
LIMITE_DA_LINHA = 500
PADRAO_DO_IDENTIFICADOR = re.compile(r"tmux:(%[0-9]+)")
PADRAO_DO_PANE = re.compile(r"%[0-9]+")
# O que o tmux diz quando o pane ou o servidor já não existem; fechar de novo não é erro.
# What tmux says when the pane or the server no longer exist; closing again is not an error.
# "server exited unexpectedly": ao matar o último pane a sessão acaba e o servidor sai; um segundo
# `kill-pane` alcança o servidor enquanto ele sai (corrida vista no CI do Linux).
# "server exited unexpectedly": killing the last pane ends the session and the server exits; a
# second `kill-pane` reaches the server while it is exiting (a race seen on the Linux CI).
JA_FECHADO = ("can't find", "no server running", "error connecting", "server exited unexpectedly")
# As suas teclas e o mouse vêm primeiro; as linhas de segurança vêm depois, para valerem por cima.
# Your keys and mouse come first; the security lines come after, so they win.
CONF = "\n".join((
    "source-file -q ~/.tmux.conf",
    "source-file -q ~/.config/tmux/tmux.conf",
    "set -g remain-on-exit on",
    "set -g allow-rename off",
    "set -g automatic-rename off",
    "set -g set-clipboard off",
    "set -g allow-passthrough off",
    "set -g allow-set-title off",
    "set -g history-limit 50000",
)) + "\n"


class AdaptadorTmux:
    def __init__(self, tmux, socket, pasta_estado, relogio, sessao, executar=subprocess.run,
                 estavel_s=2.0, intervalo_s=0.5):
        self._tmux = str(tmux)
        self._socket = identificador("socket", socket)
        self._sessao = identificador("sessao", sessao)
        self._relogio = relogio
        self._executar = executar
        self._estavel_s = estavel_s
        self._intervalo_s = intervalo_s
        pasta_estado = Path(pasta_estado)
        pasta_estado.mkdir(parents=True, exist_ok=True)
        self._conf = pasta_estado / "tmux.conf"
        # O tmux só lê o `-f` quando o servidor sobe; gravar aqui vale para o próximo servidor.
        # tmux only reads `-f` when the server starts; writing here applies to the next server.
        self._conf.write_text(CONF, encoding="utf-8", newline="\n")

    # -- infraestrutura / plumbing --

    def _rodar(self, *args):
        argv = [self._tmux, "-L", self._socket, "-f", str(self._conf), *args]
        try:
            return self._executar(
                argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                timeout=PRAZO_DO_COMANDO_S, check=False,
            )
        except subprocess.TimeoutExpired as erro:
            raise AdaptadorErro(f"o tmux {args[0]} passou de {PRAZO_DO_COMANDO_S} s") from erro
        except OSError as erro:
            raise AdaptadorErro(
                f"não consegui rodar o tmux ({linha_segura(erro.strerror or erro.__class__.__name__, 80)})",
            ) from erro

    def _exigir(self, *args):
        processo = self._rodar(*args)
        if processo.returncode != 0:
            motivo = linha_segura(processo.stderr.strip() or f"código {processo.returncode}", 200)
            raise AdaptadorErro(f"tmux {args[0]}: {motivo}")
        return processo

    @staticmethod
    def _pane(ident):
        """O `%N` do identificador `tmux:%N`; qualquer outro formato é erro antes de chamar o tmux.
        The `%N` of identifier `tmux:%N`; any other format is an error before calling tmux."""
        encontrado = PADRAO_DO_IDENTIFICADOR.fullmatch(ident) if isinstance(ident, str) else None
        if encontrado is None:
            raise AdaptadorErro(f"identificador fora do formato tmux:%N: {linha_segura(str(ident), 40)!r}")
        return encontrado.group(1)

    def _vivo(self, pane):
        processo = self._rodar("display-message", "-p", "-t", pane, "#{pane_dead}")
        return processo.returncode == 0 and processo.stdout.strip() == "0"

    # -- o contrato do Adaptador / the Adaptador contract --

    def abrir(self, titulo, pasta, linha):
        """Abre uma janela na sessão do roteador (criando a sessão se faltar); devolve `tmux:%N`.
        Opens a window in the router's session (creating the session if missing); returns `tmux:%N`."""
        titulo = identificador("titulo", titulo)
        comando = comando_da_janela(pasta, linha)
        alvo = f"={self._sessao}"
        if self._rodar("has-session", "-t", alvo).returncode == 0:
            args = ["new-window", "-d", "-t", f"{alvo}:", "-n", titulo, "-c", str(pasta)]
        else:
            args = ["new-session", "-d", "-s", self._sessao, "-n", titulo, "-c", str(pasta),
                    "-x", "200", "-y", "50"]
        saida = self._exigir(*args, "-P", "-F", "#{pane_id}", comando).stdout
        pane = saida[:-1] if saida.endswith("\n") else saida
        if not PADRAO_DO_PANE.fullmatch(pane):
            raise AdaptadorErro(f"o tmux devolveu um pane fora do formato %N: {linha_segura(saida, 40)!r}")
        return f"tmux:{pane}"

    def pronto(self, ident, timeout_s):
        """True quando a janela está viva e a tela, não vazia, fica igual por `estavel_s`.
        Janela morta ou prazo esgotado: False. Só o relógio injetado conta o tempo.
        True when the window is alive and the non-empty screen stays the same for `estavel_s`.
        Dead window or timeout: False. Only the injected clock counts time."""
        pane = self._pane(ident)
        limite = self._relogio.agora() + timeout_s
        anterior = desde = None
        while True:
            if not self._vivo(pane):
                return False
            captura = self._rodar("capture-pane", "-p", "-t", pane)
            if captura.returncode != 0:
                return False
            tela, agora = captura.stdout, self._relogio.agora()
            if not tela.strip():
                anterior = None
            elif tela != anterior:
                anterior, desde = tela, agora
            elif agora - desde >= self._estavel_s:
                return True
            if agora >= limite:
                return False
            self._relogio.dormir(self._intervalo_s)

    def digitar(self, ident, linha):
        """Digita `linha` literal (`-l`, depois de `--`) e só depois manda o Enter, separado.
        O tmux não recusa digitação: devolve sempre True (o erro dele sobe como `AdaptadorErro`).
        Types `linha` literally (`-l`, after `--`) and only then sends Enter, separately. tmux
        does not refuse typing: always returns True (its error rises as `AdaptadorErro`)."""
        pane = self._pane(ident)
        if (not isinstance(linha, str) or not linha or len(linha) > LIMITE_DA_LINHA
                or tem_controle(linha)):
            raise AdaptadorErro(f"a linha deve ter de 1 a {LIMITE_DA_LINHA} caracteres, sem controle")
        self._exigir("send-keys", "-t", pane, "-l", "--", linha)
        self._relogio.dormir(PAUSA_ANTES_DO_ENTER_S)
        self._exigir("send-keys", "-t", pane, "Enter")
        return True

    def vivo(self, ident):
        """True se o processo da janela roda; `remain-on-exit` deixa a tela da morta, e ela conta como morta.
        True if the window process runs; `remain-on-exit` keeps a dead one's screen, and it counts as dead."""
        return self._vivo(self._pane(ident))

    def causa_da_saida(self, ident):
        """O tmux não diz por que o pane saiu / tmux does not say why the pane exited."""
        return None

    def fechar(self, ident):
        """Mata o pane; um pane que já não existe não é erro / Kills the pane; a pane that is gone is not an error."""
        processo = self._rodar("kill-pane", "-t", self._pane(ident))
        if processo.returncode != 0 and not any(texto in processo.stderr for texto in JA_FECHADO):
            raise AdaptadorErro(f"tmux kill-pane: {linha_segura(processo.stderr.strip(), 200)}")
