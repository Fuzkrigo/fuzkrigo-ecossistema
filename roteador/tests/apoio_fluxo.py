"""Base dos testes de fluxo do núcleo, sem casos próprios.
Base of the core flow tests, with no cases of its own.
"""
from roteador.tests.test_nucleo_basico import Base


class Fluxo(Base):
    """Apoio dos grupos: abrir pelo título, ler a instrução, ordem das reações dos agentes.
    Group support: opening by title, reading the instruction, the order of the agents' reactions."""

    def aberturas(self, titulo):
        return [op for op in self.c.adaptador.operacoes if op[0] == "abrir" and op[2] == titulo]

    def instrucao(self, pasta, base):
        return self.arquivo(pasta, f".orquestra/roteador/{base}.md")

    def tipos(self):
        return [e["tipo"] for e in self.c.eventos()]

    def posicao(self, chave):
        return self.c.adaptador.agentes.index(chave)
