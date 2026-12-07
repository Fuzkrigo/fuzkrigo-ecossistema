"""O que o núcleo compartilha: as peças injetadas e o estado em memória.
What the core shares: the injected pieces and the in-memory state.

O estado (`d`) é o que está em `estado.json`: o núcleo muda `d` e chama `salvar` antes do
efeito seguinte. O plano e as leituras em andamento ficam aqui só para não repetir trabalho.
The state (`d`) is what is in `estado.json`: the core changes `d` and calls `salvar` before
the next effect. The plan and the readings in progress live here only to avoid repeated work.
"""
from pathlib import Path

from roteador import mensagens
from roteador.estado import EstadoInvalido
from roteador.limpeza import linha_segura
from roteador.plano import Plano

LIMITE_DA_LINHA = 300


class Ambiente:
    def __init__(self, issue, repo, catalogo, nos, grafo, estado, adaptador, git, planejador,
                 interface, relogio, raiz_textos, home, ai_jail, conferir_perfil):
        self.issue = issue
        self.repo = repo
        self.catalogo = catalogo
        self.nos = nos
        self.grafo = grafo
        self.estado = estado
        self.adaptador = adaptador
        self.git = git
        self.planejador = planejador
        self.interface = interface
        self.relogio = relogio
        self.raiz_textos = Path(raiz_textos)
        self.home = Path(home)
        self.ai_jail = Path(ai_jail)
        self.conferir_perfil = conferir_perfil
        self.d = self._carregar()
        self.plano = Plano.de_dict(self.d["plano"]) if self.d["plano"] else None

    def _carregar(self):
        worktree = self.git.worktree_da_issue()
        dados = self.estado.ler()
        if dados is None:
            return self.estado.novo(worktree, self.grafo.ordem[0])
        if dados["issue"] != self.issue or dados["repo"] != self.repo or dados["worktree"] != str(worktree):
            raise EstadoInvalido("estado: o estado gravado é de outra issue, outro repositório ou outra worktree")
        return dados

    @property
    def worktree_da_issue(self):
        return Path(self.d["worktree"])

    @property
    def ids_do_plano(self):
        return self.plano.ids if self.plano else frozenset()

    def salvar(self):
        self.estado.gravar(self.d)

    def evento(self, tipo, **campos):
        self.estado.evento(self.relogio.agora(), tipo, **campos)

    def perguntar(self, titulo, linhas, opcoes):
        """Pergunta ao usuário com todo texto limpo (I8) e registra a resposta no evento.
        Asks the user with all text cleaned (I8) and records the answer in the event."""
        limpas = [linha_segura(linha, LIMITE_DA_LINHA) for linha in linhas]
        resposta = self.interface.perguntar(titulo, limpas, opcoes)
        self.evento("pergunta", titulo=titulo, resposta=resposta)
        return resposta

    def parar(self, motivo):
        """Grava o motivo e deixa o núcleo parado / Records the reason and leaves the core stopped."""
        self.d["parada"] = motivo
        self.evento("parada", motivo=motivo)
        self.salvar()

    def rodada_do(self, job):
        return mensagens.Rodada(self.issue, job["no"], job["agente"], job["tarefa"], job["rodada"])
