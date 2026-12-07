"""Versões falsas das peças do núcleo, para a issue inteira rodar nos testes.
Fake versions of the core's pieces, so a whole issue runs in the tests.

O adaptador falso faz os agentes falsos agirem: ao receber uma linha, lê o arquivo de
instrução que ela cita (como um agente de verdade) e grava a entrega que o roteiro manda,
ou a padrão. O relógio só anda quando o teste ou o núcleo mandam.
The fake adapter makes the fake agents act: on receiving a line it reads the instruction
file the line cites (like a real agent) and writes the delivery the script says, or the
default one. The clock only moves when the test or the core says so.
"""
import json
import re
import shlex
import tempfile
from pathlib import Path
from types import SimpleNamespace

from roteador import catalogo, grafo, nos
from roteador.estado import Estado
from roteador.nucleo import Roteador
from roteador.plano import Plano, TarefaDoPlano
from roteador.tests.apoio import RAIZ

STATUS_PADRAO = {"conferencia": "aprovado", "revisao": "aprovado", "seguranca": "aprovado"}
STATUS_COM_DETALHES = {"bloqueado", "reprovado", "precisa_de_voce"}
TITULO_PADRAO_DA_VALIDACAO = "Validar as faixas"
ROTULOS = ("Issue", "Nó", "Agente", "Tarefa", "Rodada")


def plano_padrao():
    """Duas faixas e três tarefas / Two lanes and three tasks."""
    return Plano(
        {
            "T-001": TarefaDoPlano("backend", ("src/a.py", "tests/test_a.py")),
            "T-002": TarefaDoPlano("backend", ("src/b.py", "tests/test_b.py")),
            "T-003": TarefaDoPlano("frontend", ("web/c.js",)),
        },
        {"api": ("T-001", "T-002"), "tela": ("T-003",)},
    )


def bloco(titulo, *comandos):
    """Um bloco de commit do git falso / A commit block from the fake git."""
    from roteador.interfaces import Bloco  # no 2d-4b; fica aqui para só os casos de commit dependerem dele
    return Bloco(titulo, tuple(comandos))


def plano_de_quatro():
    """Duas faixas e quatro tarefas, para a issue inteira / Two lanes and four tasks, for the whole issue."""
    return Plano(
        {
            "T-001": TarefaDoPlano("backend", ("src/a.py", "tests/test_a.py")),
            "T-002": TarefaDoPlano("backend", ("src/b.py", "tests/test_b.py")),
            "T-003": TarefaDoPlano("frontend", ("web/c.js",)),
            "T-004": TarefaDoPlano("frontend", ("web/d.js",)),
        },
        {"api": ("T-001", "T-002"), "tela": ("T-003", "T-004")},
    )


class RelogioFalso:
    def __init__(self, inicio=1000.0, limite_de_sonos=3000):
        self.t = inicio
        self.sonos = 0
        self.limite = limite_de_sonos
        self.gancho = None

    def agora(self):
        return self.t

    def dormir(self, segundos):
        self.sonos += 1
        if self.sonos > self.limite:
            raise AssertionError("o roteador dormiu demais: a issue não termina")
        self.avancar(segundos)

    def avancar(self, segundos):
        self.t += segundos
        if self.gancho:
            self.gancho(self.t)


class InterfaceFalsa:
    """Respostas programadas `(trecho do título, chave ou texto)`; pergunta fora do roteiro falha.
    `padrao` (`trecho do título -> chave`) responde sem barulho a perguntas que o caso não quer
    programar: a resposta não entra em `perguntadas` nem gasta `respostas`. Uma resposta programada
    para o mesmo título vale mais que o padrão.
    Programmed answers `(title fragment, key or text)`; a question outside the script fails.
    `padrao` (`title fragment -> key`) quietly answers questions the case does not want to
    program: the answer does not enter `perguntadas` nor use up `respostas`. A programmed answer
    for the same title wins over the default."""

    def __init__(self, *respostas, padrao=None):
        self.respostas = list(respostas)
        self.padrao = dict(padrao or {})
        self.mostradas = []
        self.perguntadas = []

    def mostrar(self, linha):
        self.mostradas.append(linha)

    def _padrao_de(self, titulo):
        return next((chave for trecho, chave in self.padrao.items() if trecho in titulo), None)

    def _proxima(self, titulo):
        """(resposta, programada) / (answer, programmed)."""
        if self.respostas and self.respostas[0][0] in titulo:
            return self.respostas.pop(0)[1], True
        padrao = self._padrao_de(titulo)
        if padrao is not None:
            return padrao, False
        if not self.respostas:
            raise AssertionError(f"pergunta não programada: {titulo!r}")
        raise AssertionError(f"esperava a pergunta {self.respostas[0][0]!r}, veio {titulo!r}")

    def perguntar(self, titulo, linhas, opcoes):
        resposta, programada = self._proxima(titulo)
        if programada:
            self.perguntadas.append((titulo, list(linhas), dict(opcoes)))
        if resposta not in opcoes:
            raise AssertionError(f"a opção {resposta!r} não existe em {list(opcoes)}")
        return resposta

    def pedir_texto(self, titulo):
        if not self.respostas or self.respostas[0][0] not in titulo:
            raise AssertionError(f"texto não programado: {titulo!r}")
        return self.respostas.pop(0)[1]


class PlanejadorFalso:
    def __init__(self, plano):
        self.plano = plano
        self.chamadas = []

    def ler_plano(self, worktree):
        self.chamadas.append(Path(worktree))
        return self.plano


class GitFalso:
    """Git com problemas de faixa, conflitos e saída do Gate configuráveis (filas).
    Git with configurable lane problems, conflicts and Gate output (queues)."""

    def __init__(self, raiz):
        self.raiz = Path(raiz)
        self.issue = self.raiz / "issue"
        self.issue.mkdir(parents=True)
        self.log = []
        self.problemas = {}
        self.conflitos = []
        self.saidas_do_gate = []
        self.blocos = []

    def worktree_da_issue(self):
        return self.issue

    def preparar_faixas(self, plano):
        self.log.append(("preparar_faixas", tuple(plano.faixas)))
        pastas = {}
        for faixa in plano.faixas:
            pastas[faixa] = self.raiz / f"faixa-{faixa}"
            pastas[faixa].mkdir(exist_ok=True)
        return pastas

    def preparar_volta(self, faixa):
        self.log.append(("preparar_volta", faixa))
        return self.raiz / f"faixa-{faixa}"

    def conferir_faixa(self, faixa, tarefas):
        self.log.append(("conferir_faixa", faixa, tuple(tarefas)))
        fila = self.problemas.get(faixa, [])
        return fila.pop(0) if fila else []

    def juntar(self):
        self.log.append(("juntar",))
        return self.conflitos.pop(0) if self.conflitos else []

    def snapshot(self, etapa):
        self.log.append(("snapshot", etapa))
        return f"snap{len(self.log)}-{etapa}"

    def gate(self):
        self.log.append(("gate",))
        return self.saidas_do_gate.pop(0) if self.saidas_do_gate else (0, "ok")

    def blocos_de_commit(self):
        return list(self.blocos)

    def executar_commit(self, bloco):
        self.log.append(("commit", bloco))


# --- ações dos agentes falsos / actions of the fake agents -------------------------------

def _texto_da_entrega(fake, ctx, campos):
    status = campos.get("status", STATUS_PADRAO.get(ctx.no, "concluido"))
    dados = {
        "issue": ctx.issue, "no": ctx.no, "agente": ctx.agente, "tarefa": ctx.tarefa,
        "rodada": ctx.rodada, "status": status, "resumo": f"RESUMO-{ctx.agente}-{ctx.no}",
        "detalhes": None, "devolver_para": [], "pedidos": [],
    }
    dados.update(campos)
    dados["status"] = status
    if status in STATUS_COM_DETALHES and dados["detalhes"] is None:
        dados["detalhes"] = fake.gravar_detalhes(ctx)
    return json.dumps(dados, ensure_ascii=False)


def ok(**campos):
    """Entrega válida, com os campos trocados / Valid delivery, with the given fields replaced."""
    return lambda fake, ctx: fake.escrever(ctx, _texto_da_entrega(fake, ctx, campos))


def com_detalhes(**campos):
    """Entrega válida com um `.md` de detalhes gravado ao lado / Valid delivery with a details `.md` beside it."""
    return lambda fake, ctx: ok(detalhes=fake.gravar_detalhes(ctx), **campos)(fake, ctx)


def pede(*agentes, **campos):
    """Entrega válida com um pedido a cada agente, cada um com o seu `.md` / Valid delivery with a request to each agent."""
    def acao(fake, ctx):
        pedidos = []
        for agente in agentes:
            relativo = f".orquestra/detalhes/pedido-{agente}-{ctx.no}-{ctx.tarefa or 'issue'}-r{ctx.rodada}.md"
            fake.gravar_arquivo(ctx, relativo, f"pergunta para {agente}\n")
            pedidos.append({"agente": agente, "detalhes": relativo})
        ok(pedidos=pedidos, **campos)(fake, ctx)
    return acao


def invalida(texto="{isto nao e json"):
    return lambda fake, ctx: fake.escrever(ctx, texto)


def silencio():
    return lambda fake, ctx: None


def metades(**campos):
    """Grava a primeira metade agora e o resto um segundo depois / First half now, rest a second later."""
    def acao(fake, ctx):
        texto = _texto_da_entrega(fake, ctx, campos)
        fake.escrever(ctx, texto[: len(texto) // 2])
        fake.agendar(1.0, lambda: fake.escrever(ctx, texto))
    return acao


def depois(segundos, acao):
    return lambda fake, ctx: fake.agendar(segundos, lambda: acao(fake, ctx))


class AdaptadorFalso:
    """Registra cada operação e faz os agentes falsos agirem / Records each operation and makes the fake agents act."""

    def __init__(self, relogio, roteiro=None):
        self.relogio = relogio
        self.roteiro = {chave: valor if isinstance(valor, list) else [valor]
                        for chave, valor in (roteiro or {}).items()}
        relogio.gancho = self._vencidas
        self.operacoes = []
        self.linhas = []
        self.janelas = {}
        self.agendadas = []
        self.conhecidas = {}
        self.consumidas = {}
        self.nao_prontos = 0
        self.bloqueios = 0
        self.causas = {}
        self.agentes = []

    def abrir(self, titulo, pasta, linha):
        ident = f"j{len(self.janelas) + 1}"
        self.janelas[ident] = {"pasta": Path(pasta), "titulo": titulo, "aberta": True}
        self.operacoes.append(("abrir", ident, titulo))
        prompt = shlex.split(linha)[-1]
        self.linhas.append(prompt)
        self._reagir(ident, prompt)
        return ident

    def pronto(self, ident, timeout_s):
        if self.nao_prontos > 0:
            self.nao_prontos -= 1
            return False
        return True

    def digitar(self, ident, linha):
        """`bloqueios` > 0 recusa a digitação (como o Orca com um menu na tela) e devolve False.
        `bloqueios` > 0 refuses the typing (like Orca with a menu on screen) and returns False."""
        if self.bloqueios > 0:
            self.bloqueios -= 1
            self.operacoes.append(("bloqueado", ident, linha))
            return False
        self.operacoes.append(("digitar", ident, linha))
        self.linhas.append(linha)
        self._reagir(ident, linha)
        return True

    def vivo(self, ident):
        return self.janelas[ident]["aberta"]

    def causa_da_saida(self, ident):
        """None, como o tmux, salvo se o teste der uma causa / None, like tmux, unless the test sets one."""
        return self.causas.get(ident)

    def fechar(self, ident):
        self.operacoes.append(("fechar", ident))
        self.janelas[ident]["aberta"] = False

    # -- o lado dos agentes / the agents' side --

    def agendar(self, segundos, funcao):
        self.agendadas.append((self.relogio.agora() + segundos, funcao))

    def _vencidas(self, agora):
        vencidas = [item for item in self.agendadas if item[0] <= agora]
        self.agendadas = [item for item in self.agendadas if item[0] > agora]
        for _, funcao in sorted(vencidas, key=lambda item: item[0]):
            funcao()

    def _contexto(self, pasta, instrucao, entrega):
        texto = (pasta / instrucao).read_text(encoding="utf-8") if (pasta / instrucao).exists() else ""
        if re.search(r"^Issue: .+$", texto, re.MULTILINE):
            campos = {r: re.search(rf"^{r}: (.+)$", texto, re.MULTILINE) for r in ROTULOS}
            tarefa = campos["Tarefa"].group(1) if campos["Tarefa"] else None
            self.conhecidas[entrega] = (
                campos["Issue"].group(1), campos["Nó"].group(1), campos["Agente"].group(1),
                tarefa, int(campos["Rodada"].group(1)),
            )
        issue, no, agente, tarefa, rodada = self.conhecidas[entrega]
        return SimpleNamespace(
            pasta=pasta, entrega=entrega, issue=issue, no=no, agente=agente, tarefa=tarefa,
            rodada=rodada, chave=(no, agente, tarefa, rodada),
        )

    def _reagir(self, ident, linha):
        pasta = self.janelas[ident]["pasta"]
        entrega = re.search(r"Grave a entrega em (\S+\.json)\.", linha).group(1)
        instrucao = re.search(r"Leia (\S+\.md) e", linha).group(1)
        ctx = self._contexto(pasta, instrucao, entrega)
        self.agentes.append(ctx.chave)
        fila = self.roteiro.get(ctx.chave, [])
        vez = self.consumidas.get(ctx.chave, 0)
        self.consumidas[ctx.chave] = vez + 1
        (fila[vez] if vez < len(fila) else ok())(self, ctx)

    def escrever(self, ctx, texto):
        alvo = ctx.pasta / ctx.entrega
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8")

    def gravar_arquivo(self, ctx, relativo, texto):
        alvo = ctx.pasta / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8")

    def gravar_detalhes(self, ctx, texto="detalhes do agente falso\n"):
        relativo = f".orquestra/detalhes/{ctx.no}-{ctx.agente}-{ctx.tarefa or 'issue'}-r{ctx.rodada}.md"
        self.gravar_arquivo(ctx, relativo, texto)
        return relativo


class ConferidorFalso:
    """Faz o papel de `caixa.conferir_perfil`: registra a chamada na lista de operações do
    adaptador (para checar a ordem) e levanta ou mexe em algo se o teste mandar.
    Stands in for `caixa.conferir_perfil`: records the call in the adapter's operation list
    (to check the order) and raises or tampers with something if the test says so."""

    def __init__(self, operacoes):
        self.operacoes = operacoes
        self.chamadas = []
        self.excecao = None
        self.gancho = None

    def __call__(self, ai_jail, pasta, cli):
        self.chamadas.append((ai_jail, Path(pasta), cli))
        self.operacoes.append(("conferir", cli))
        if self.gancho:
            self.gancho(ai_jail, Path(pasta), cli)
        if self.excecao:
            raise self.excecao


class Cenario:
    """Monta o `Roteador` com todos os falsos, numa pasta temporária.
    Builds the `Roteador` with every fake, in a temporary folder."""

    def __init__(self, teste, plano=None, roteiro=None, respostas=(), padrao=None):
        pasta = tempfile.TemporaryDirectory()
        teste.addCleanup(pasta.cleanup)
        base = Path(pasta.name).resolve()
        self.home = base / "home"
        self.home.mkdir()
        self.relogio = RelogioFalso()
        self.adaptador = AdaptadorFalso(self.relogio, roteiro)
        self.git = GitFalso(base / "git")
        self.ai_jail = Path("/opt/fake/ai-jail")
        self.conferidor = ConferidorFalso(self.adaptador.operacoes)
        self.planejador = PlanejadorFalso(plano or plano_padrao())
        padrao = {TITULO_PADRAO_DA_VALIDACAO: "aprovar"} if padrao is None else padrao
        self.interface = InterfaceFalsa(*respostas, padrao=padrao)
        self.catalogo = catalogo.carregar(RAIZ)
        self.nos = nos.carregar(RAIZ, self.catalogo)
        self.grafo = grafo.carregar(RAIZ, self.nos, self.catalogo)
        self.estado = Estado.abrir("fuzkrigo-ecossistema", "42", self.git.worktree_da_issue(),
                                   self.home, str(base / "xdg"))
        self.roteador = self.novo_roteador()

    def novo_roteador(self):
        return Roteador(
            "42", "fuzkrigo-ecossistema", self.catalogo, self.nos, self.grafo, self.estado,
            self.adaptador, self.git, self.planejador, self.interface, self.relogio, RAIZ, self.home,
            self.ai_jail, self.conferidor,
        )

    def rodar_ate(self, etapa, maximo=5000):
        """Passos até a etapa começar; falha se o roteador parar antes.
        Steps until the step starts; fails if the router stops before."""
        for _ in range(maximo):
            if self.roteador.etapa == etapa and self.roteador.fase == "inicio":
                return
            if not self.roteador.passo():
                raise AssertionError(f"o roteador parou em {self.roteador.etapa!r} antes de {etapa!r}")
        raise AssertionError(f"{maximo} passos sem chegar em {etapa!r}")

    def eventos(self):
        texto = (self.estado.pasta / "eventos.jsonl").read_text(encoding="utf-8")
        return [json.loads(linha) for linha in texto.splitlines()]

    def snapshots(self):
        return [item[1] for item in self.git.log if item[0] == "snapshot"]
