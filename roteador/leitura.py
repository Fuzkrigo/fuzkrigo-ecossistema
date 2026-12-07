"""Leitura defensiva da entrega e dos arquivos que ela cita.
Defensive reading of the delivery and of the files it cites.

Tudo o que um agente grava é dado hostil (I5): link simbólico no lugar de pasta
ou de arquivo faria o roteador ler fora da worktree, chave repetida mostra um
valor a cada leitor, e `NaN` e `true` passam por número no Python. Este módulo só
lê e confere; quem decide o que a entrega significa é `entrega.py`.
Everything an agent writes is hostile data (I5): a symlink in place of a folder
or file would make the router read outside the worktree, a repeated key shows a
different value to each reader, and `NaN` and `true` pass as numbers in Python.
This module only reads and checks; `entrega.py` decides what the delivery means.
"""
import json
import os
import stat
import unicodedata
from pathlib import Path

from roteador.catalogo import tem_controle as _tem_controle_do_catalogo
from roteador.limpeza import SURROGATE_SOLTO, linha_segura

LIMITE_DA_ENTREGA = 16 * 1024
LIMITE_DOS_DETALHES = 256 * 1024
LIMITE_DO_CAMINHO = 200
PASTA_ORQUESTRA = ".orquestra"
PASTA_DAS_ENTREGAS = ".orquestra/entregas"
BOM_UTF8 = b"\xef\xbb\xbf"


class Recusa(Exception):
    """A entrega não pôde ser lida; `campo` é "arquivo" ou "json".
    The delivery could not be read; `campo` is "arquivo" or "json"."""

    def __init__(self, campo, mensagem):
        super().__init__(mensagem)
        self.campo = campo
        self.mensagem = mensagem


def tem_controle(texto):
    """Controle, separador de linha, surrogate solto ou caractere invisível.
    O invisível é a categoria Unicode Cf (U+202E, U+2066 a U+2069, U+200B, U+FEFF e afins):
    inverte a direção do texto ou some no terminal, e `limpeza.py` (em paridade com o
    motor) não o remove, então a entrega é que o recusa.
    Control, line separator, lone surrogate or invisible character. The invisible one is
    Unicode category Cf: it flips the text direction or vanishes in the terminal, and
    `limpeza.py` (kept in parity with the engine) does not strip it, so the delivery
    is what refuses it."""
    return (
        _tem_controle_do_catalogo(texto)
        or SURROGATE_SOLTO.search(texto) is not None
        or any(unicodedata.category(caractere) == "Cf" for caractere in texto)
    )


def e_link(caminho, info):
    """Link simbólico, ou junção no Windows / Symlink, or junction on Windows."""
    if stat.S_ISLNK(info.st_mode):
        return True
    e_juncao = getattr(os.path, "isjunction", None)
    return bool(e_juncao and e_juncao(caminho))


def _estado(caminho, rotulo, ausente):
    """`lstat` sem seguir link; ausência e falha viram mensagem.
    `lstat` without following links; absence and failure become a message."""
    try:
        return os.lstat(caminho)
    except FileNotFoundError:
        return ausente
    except OSError as erro:
        raise Recusa("arquivo", f"{rotulo} nao pode ser lido ({erro.strerror})") from erro


def _conferir_pasta(worktree, rotulo):
    """Pasta comum: existe, é pasta e não é link / A plain folder: exists, is a folder, not a link."""
    caminho = worktree / rotulo
    info = _estado(caminho, rotulo, None)
    if info is None:
        raise Recusa("arquivo", f"{rotulo} nao existe; crie a pasta e grave a entrega nela")
    if e_link(caminho, info):
        raise Recusa("arquivo", f"{rotulo} e um link simbolico; grave a entrega numa pasta comum")
    if not stat.S_ISDIR(info.st_mode):
        raise Recusa("arquivo", f"{rotulo} nao e uma pasta; grave a entrega numa pasta comum")


def _abrir_sem_seguir_link(caminho, rotulo):
    """Abre só leitura, binário, sem seguir link e sem travar em fifo.
    Opens read-only, binary, without following links and without blocking on a fifo."""
    flags = os.O_RDONLY
    for nome in ("O_NOFOLLOW", "O_BINARY", "O_CLOEXEC", "O_NONBLOCK"):
        flags |= getattr(os, nome, 0)
    try:
        return os.open(caminho, flags)
    except OSError as erro:
        raise Recusa("arquivo", f"{rotulo} nao pode ser aberto ({erro.strerror})") from erro


def _ler_bytes(worktree, relativo):
    """Os bytes da entrega, no máximo 16 KiB / The delivery bytes, at most 16 KiB."""
    _conferir_pasta(worktree, PASTA_ORQUESTRA)
    _conferir_pasta(worktree, PASTA_DAS_ENTREGAS)
    caminho = worktree / relativo
    info = _estado(caminho, relativo, None)
    if info is None:
        raise Recusa("arquivo", f"a entrega nao existe em {relativo}; grave nesse caminho")
    if e_link(caminho, info) or not stat.S_ISREG(info.st_mode):
        raise Recusa(
            "arquivo", f"{relativo} e um link simbolico ou nao e arquivo comum; grave um arquivo comum",
        )
    descritor = _abrir_sem_seguir_link(caminho, relativo)
    with os.fdopen(descritor, "rb") as arquivo:
        aberto = os.fstat(arquivo.fileno())
        if not stat.S_ISREG(aberto.st_mode):
            raise Recusa("arquivo", f"{relativo} deixou de ser arquivo comum; grave um arquivo comum")
        dados = arquivo.read(LIMITE_DA_ENTREGA + 1)
    if len(dados) > LIMITE_DA_ENTREGA:
        tamanho = max(aberto.st_size, len(dados))
        raise Recusa(
            "arquivo",
            f"a entrega tem {tamanho} bytes; o maximo e {LIMITE_DA_ENTREGA} (16 KiB); "
            "resuma e mova o texto longo para o .md dos detalhes",
        )
    return dados


def _decodificar(dados):
    """UTF-8 estrito, sem BOM / Strict UTF-8, no BOM."""
    if dados.startswith(BOM_UTF8):
        raise Recusa("arquivo", "a entrega comeca com BOM; grave em UTF-8 sem BOM")
    try:
        return dados.decode("utf-8")
    except UnicodeDecodeError as erro:
        raise Recusa("arquivo", f"a entrega nao e UTF-8 valido (byte {erro.start}); grave em UTF-8") from erro


def sem_repeticao(pares):
    """Objeto JSON que recusa chave repetida; pública porque o adaptador Orca usa a mesma regra.
    JSON object that refuses a repeated key; public because the Orca adapter uses the same rule."""
    objeto = {}
    for chave, valor in pares:
        if chave in objeto:
            raise ValueError(f"chave repetida: {linha_segura(chave, 40)}")
        objeto[chave] = valor
    return objeto


def recusar_constante(nome):
    """NaN, Infinity e -Infinity não são JSON; pública pelo mesmo motivo de `sem_repeticao`.
    NaN, Infinity and -Infinity are not JSON; public for the same reason as `sem_repeticao`."""
    raise ValueError(f"{nome} nao e JSON valido")


def _decodificar_json(texto):
    try:
        dados = json.loads(texto, object_pairs_hook=sem_repeticao, parse_constant=recusar_constante)
    except (ValueError, RecursionError) as erro:
        # RecursionError: aninhamento fundo cabe em 16 KiB / deep nesting fits in 16 KiB.
        raise Recusa("json", f"a entrega nao e JSON valido: {erro}; corrija e grave de novo") from erro
    if not isinstance(dados, dict):
        raise Recusa("json", "o topo do JSON deve ser um objeto { ... }, nao lista nem valor solto")
    return dados


def ler_json(worktree, relativo):
    """Lê, confere e decodifica a entrega; qualquer falha é `Recusa`.
    Reads, checks and decodes the delivery; any failure is a `Recusa`."""
    return _decodificar_json(_decodificar(_ler_bytes(Path(worktree), relativo)))


def _problema_no_texto(valor):
    """Forma do caminho dos detalhes, sem tocar o disco.
    Shape of the details path, without touching the disk."""
    if not isinstance(valor, str):
        return "deve ser texto com o caminho de um .md dentro de .orquestra/"
    if len(valor) > LIMITE_DO_CAMINHO:
        return f"tem mais de {LIMITE_DO_CAMINHO} caracteres; use um caminho mais curto"
    if "\\" in valor or ":" in valor or tem_controle(valor):
        return (
            "nao pode ter barra invertida, dois-pontos, caractere de controle nem caractere "
            "invisivel; use / como separador"
        )
    if not valor.startswith(PASTA_ORQUESTRA + "/") or not valor.endswith(".md"):
        return "deve ficar em .orquestra/ e terminar em .md"
    if any(parte in {"", ".", ".."} for parte in valor.split("/")):
        return "nao pode ter segmento vazio, . ou .. ; use caminho relativo direto"
    return None


def _problema_no_disco(worktree, valor):
    """Cada componente existe, não é link; o último é .md comum até 256 KiB.
    Each component exists and is not a link; the last is a plain .md up to 256 KiB."""
    partes = valor.split("/")
    atual = worktree
    for indice, parte in enumerate(partes):
        atual = atual / parte
        try:
            info = _estado(atual, valor, None)
        except Recusa as recusa:
            return recusa.mensagem
        if info is None:
            return "o arquivo nao existe; grave o .md antes da entrega"
        if e_link(atual, info):
            return f"{'/'.join(partes[:indice + 1])} e um link simbolico; use arquivo e pastas comuns"
        ultimo = indice == len(partes) - 1
        if ultimo and not stat.S_ISREG(info.st_mode):
            return "nao e arquivo comum"
        if not ultimo and not stat.S_ISDIR(info.st_mode):
            return f"{'/'.join(partes[:indice + 1])} nao e uma pasta"
    if info.st_size > LIMITE_DOS_DETALHES:
        return f"tem {info.st_size} bytes; o maximo e {LIMITE_DOS_DETALHES} (256 KiB); divida o texto"
    return None


def problema_nos_detalhes(worktree, valor):
    """Motivo de o caminho dos detalhes não valer, ou None se vale.
    Reason the details path is not valid, or None if it is."""
    return _problema_no_texto(valor) or _problema_no_disco(Path(worktree), valor)
