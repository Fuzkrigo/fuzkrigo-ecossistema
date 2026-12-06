"""Estado da issue, fora de qualquer pasta que agente grava (invariante I7).
Issue state, outside any folder an agent writes (invariant I7).

O que o roteador abriu, os snapshots, as voltas e as perguntas pendentes vivem em
`$XDG_STATE_HOME/fuzkrigo-roteador/<repo>/<issue>/`. O arquivo está em disco, então
é lido como entrada não confiável: versão, chaves e tipos são conferidos (fail fast).
What the router opened, the snapshots, the give-backs and pending questions live in
`$XDG_STATE_HOME/fuzkrigo-roteador/<repo>/<issue>/`. The file is on disk, so it is
read as untrusted input: version, keys and types are checked (fail fast).
"""
import contextlib
import json
import os
import uuid
from pathlib import Path

from roteador.limpeza import linha_segura
from roteador.perfis import PADRAO_DE_IDENTIFICADOR

VERSAO = 1
MODO_DA_PASTA = 0o700
PASTAS_DE_AGENTE = (".claude", ".codex", ".gemini")
LIMITE_DO_TEXTO_DO_EVENTO = 200

OPCIONAL, MAPA, LISTA = "opcional", "mapa", "lista"


def _janela():
    return {
        "agente": str, "no": str, "tarefa": (OPCIONAL, str), "faixa": (OPCIONAL, str),
        "worktree": str, "ident": (OPCIONAL, str), "sessao": (OPCIONAL, str), "momento": float,
    }


def _espera():
    return {
        "janela": str, "no": str, "agente": str, "tarefa": (OPCIONAL, str), "rodada": int,
        "linha": (OPCIONAL, str), "invalida": (OPCIONAL, (LISTA, int)),
        "vista": (OPCIONAL, {"assinatura": (LISTA, int), "desde": float}),
    }


def _faixa():
    return {
        "agente": str, "worktree": str, "fila": (LISTA, str), "feitas": (LISTA, str),
        "relatorios": (MAPA, (LISTA, str)),
    }


def _grupo_de_pedidos():
    """Quem pediu, quais pedidos ainda não entregaram e os relatórios que já chegaram.
    Who asked, which requests have not delivered yet and the reports that already arrived."""
    return {
        "de": str, "no": str, "agente": str, "tarefa": (OPCIONAL, str), "rodada": int,
        "destino": str, "pendentes": (LISTA, str), "relatorios": (LISTA, str),
    }


def _consulta():
    return {
        "origem": str, "tarefas": (LISTA, str), "relatorio": str, "fila": (LISTA, str),
        "diagnosticos": (MAPA, (LISTA, str)),
    }


def _bloqueio():
    return {
        "agente": str, "no": str, "tarefa": (OPCIONAL, str), "faixa": (OPCIONAL, str),
        "janela": str, "relatorio": str, "fase": str,
    }


def _acao():
    return {"tipo": str, "janela": str}


def _plano():
    return {
        "tarefas": (MAPA, {"agente": str, "arquivos": (LISTA, str)}),
        "faixas": (MAPA, (LISTA, str)),
    }


ESQUEMA = {
    "versao": int, "issue": str, "repo": str, "worktree": str,
    "etapa": str, "fase": str, "volta_ativa": bool,
    "plano": (OPCIONAL, _plano()), "faixas": (MAPA, _faixa()),
    "janelas": (MAPA, _janela()), "esperando": (LISTA, _espera()),
    "rodadas": (MAPA, int), "voltas": (MAPA, int), "limites_extra": (MAPA, int),
    "reprovacoes": (MAPA, int), "erros_de_entrega": (MAPA, int),
    "rodadas_com_pedido": (MAPA, int), "pedidos": (LISTA, _grupo_de_pedidos()),
    "consulta": (OPCIONAL, _consulta()), "bloqueio": (OPCIONAL, _bloqueio()),
    "fila_de_bloqueios": (LISTA, _bloqueio()),
    "acao": (OPCIONAL, _acao()), "bloco": int,
    "snapshots": (MAPA, str), "pergunta": (OPCIONAL, str), "parada": (OPCIONAL, str),
}


class EstadoInvalido(ValueError):
    """O estado em disco ou o que se quer gravar não obedece ao esquema.
    The on-disk state, or what is about to be written, does not follow the schema."""


class EstadoRecusado(RuntimeError):
    """O roteador não pode começar: pasta perigosa ou trava existente.
    The router cannot start: dangerous folder or an existing lock."""


def _erro(caminho, motivo):
    return EstadoInvalido(f"estado: campo '{caminho}': {motivo}")


def _tipo_simples(valor, tipo, caminho):
    if tipo is float:
        ok = isinstance(valor, (int, float)) and not isinstance(valor, bool)
    elif tipo is int:
        ok = isinstance(valor, int) and not isinstance(valor, bool)
    else:
        ok = isinstance(valor, tipo)
    if not ok:
        raise _erro(caminho, f"deve ser {tipo.__name__}")


def _filho(caminho, chave):
    """Caminho do campo filho, com o nome limpo / Child field path, with the name cleaned."""
    nome = linha_segura(str(chave), 40)
    return f"{caminho}.{nome}" if caminho else nome


def _registro(valor, esquema, caminho):
    if not isinstance(valor, dict):
        raise _erro(caminho, "deve ser um objeto")
    for chave in valor:
        if chave not in esquema:
            raise _erro(_filho(caminho, chave), "chave desconhecida")
    for chave in esquema:
        if chave not in valor:
            raise _erro(_filho(caminho, chave), "chave faltando")
    for chave, item in valor.items():
        _validar(item, esquema[chave], _filho(caminho, chave))


def _validar(valor, esquema, caminho):
    """Confere `valor` contra `esquema`, dizendo o caminho do campo que falhou.
    Checks `valor` against `esquema`, naming the path of the field that failed."""
    if isinstance(esquema, dict):
        _registro(valor, esquema, caminho)
    elif isinstance(esquema, tuple) and esquema[0] == OPCIONAL:
        if valor is not None:
            _validar(valor, esquema[1], caminho)
    elif isinstance(esquema, tuple) and esquema[0] == MAPA:
        if not isinstance(valor, dict):
            raise _erro(caminho, "deve ser um objeto")
        for chave, item in valor.items():
            _validar(item, esquema[1], _filho(caminho, chave))
    elif isinstance(esquema, tuple) and esquema[0] == LISTA:
        if not isinstance(valor, list):
            raise _erro(caminho, "deve ser uma lista")
        for indice, item in enumerate(valor):
            _validar(item, esquema[1], f"{caminho}[{indice}]")
    else:
        _tipo_simples(valor, esquema, caminho)


def validar(dados):
    """Valida o estado inteiro; a versão é conferida primeiro.
    Validates the whole state; the version is checked first."""
    if not isinstance(dados, dict):
        raise _erro("(topo)", "deve ser um objeto")
    versao = dados.get("versao")
    if isinstance(versao, bool) or versao != VERSAO:
        raise _erro("versao", f"a versão do estado deve ser {VERSAO}")
    _registro(dados, ESQUEMA, "")


def _dentro_de(pasta, outra):
    return pasta == outra or outra in pasta.parents


def _conferir_identificador(campo, valor):
    if not isinstance(valor, str) or not PADRAO_DE_IDENTIFICADOR.fullmatch(valor):
        raise EstadoRecusado(f"{campo} fora do padrão {PADRAO_DE_IDENTIFICADOR.pattern}")


class Estado:
    """Pasta de estado de uma issue: `estado.json`, `eventos.jsonl` e `trava`.
    One issue's state folder: `estado.json`, `eventos.jsonl` and `trava`."""

    def __init__(self, pasta, repo, issue):
        self.pasta = pasta
        self.repo = repo
        self.issue = issue

    @classmethod
    def abrir(cls, repo, issue, worktree, home, xdg_state_home=None):
        """Calcula a pasta, recusa as perigosas e a cria com modo 0o700.
        Computes the folder, refuses the dangerous ones and creates it with mode 0o700."""
        _conferir_identificador("repo", repo)
        _conferir_identificador("issue", issue)
        home = Path(home)
        base = Path(xdg_state_home) if xdg_state_home else home / ".local" / "state"
        pasta = base / "fuzkrigo-roteador" / repo / issue
        estado = cls(pasta.resolve(), repo, issue)
        estado.conferir_worktree(worktree)
        for oculta in PASTAS_DE_AGENTE:
            if _dentro_de(estado.pasta, (home / oculta).resolve()):
                raise EstadoRecusado(f"a pasta de estado ficaria dentro de ~/{oculta}, que agente grava")
        pasta.mkdir(parents=True, exist_ok=True)
        os.chmod(pasta, MODO_DA_PASTA)
        return estado

    def conferir_worktree(self, worktree):
        """Recusa uma worktree que contenha a pasta de estado (I7).
        Refuses a worktree that contains the state folder (I7)."""
        if _dentro_de(self.pasta, Path(worktree).resolve()):
            raise EstadoRecusado("a pasta de estado ficaria dentro de uma worktree, que agente grava")

    def novo(self, worktree, etapa="spec"):
        """Estado inicial, sem nada aberto / Initial state, with nothing open."""
        dados = {
            "versao": VERSAO, "issue": self.issue, "repo": self.repo, "worktree": str(worktree),
            "etapa": etapa, "fase": "inicio", "volta_ativa": False, "plano": None, "faixas": {},
            "janelas": {}, "esperando": [], "rodadas": {}, "voltas": {}, "limites_extra": {},
            "reprovacoes": {}, "erros_de_entrega": {}, "rodadas_com_pedido": {}, "pedidos": [],
            "consulta": None, "bloqueio": None, "fila_de_bloqueios": [], "acao": None, "bloco": 0,
            "snapshots": {}, "pergunta": None, "parada": None,
        }
        validar(dados)
        return dados

    def ler(self):
        """O estado gravado, validado; None se ainda não existe.
        The recorded state, validated; None if it does not exist yet."""
        caminho = self.pasta / "estado.json"
        try:
            texto = caminho.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        try:
            dados = json.loads(texto)
        except ValueError as erro:
            raise EstadoInvalido(f"estado: JSON inválido em {caminho.name}: {erro}") from erro
        validar(dados)
        return dados

    def gravar(self, dados):
        """Grava inteiro e de forma atômica (temporário, fsync, replace).
        Writes whole and atomically (temporary, fsync, replace)."""
        validar(dados)
        destino = self.pasta / "estado.json"
        temporario = self.pasta / f"estado.json.{uuid.uuid4().hex}.tmp"
        texto = json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        try:
            with open(temporario, "wb") as arquivo:
                arquivo.write(texto.encode("utf-8"))
                arquivo.flush()
                os.fsync(arquivo.fileno())
            os.replace(temporario, destino)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temporario)
            raise

    def evento(self, momento, tipo, **campos):
        """Acrescenta um evento; todo texto passa por `linha_segura` (I8).
        Appends an event; every text goes through `linha_segura` (I8)."""
        registro = {"momento": momento, "tipo": tipo}
        for nome, valor in campos.items():
            registro[nome] = linha_segura(valor, LIMITE_DO_TEXTO_DO_EVENTO) if isinstance(valor, str) else valor
        linha = json.dumps(registro, ensure_ascii=True) + "\n"
        with open(self.pasta / "eventos.jsonl", "ab") as arquivo:
            arquivo.write(linha.encode("utf-8"))

    def travar(self):
        """Cria a trava com o PID; se existir, recusa dizendo o PID.
        Creates the lock with the PID; if it exists, refuses naming the PID."""
        caminho = self.pasta / "trava"
        try:
            descritor = os.open(caminho, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as erro:
            pid = linha_segura(caminho.read_text(encoding="utf-8", errors="replace"), 20)
            raise EstadoRecusado(
                f"trava existente (PID {pid}); se esse roteador não roda mais, apague {caminho}",
            ) from erro
        with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
            arquivo.write(f"{os.getpid()}\n")

    def destravar(self):
        """Apaga a trava; sem trava não é erro / Removes the lock; no lock is not an error."""
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.pasta / "trava")
