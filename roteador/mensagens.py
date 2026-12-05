"""Mensagens do roteador para os agentes (briefing 2d-4, seção 1.4; invariante I6).
Router messages to the agents (briefing 2d-4, section 1.4; invariant I6).

O que o roteador digita numa janela é texto fixo com identificadores já validados; o
conteúdo vai num arquivo `.md` gravado pela `escrita`, nunca na linha. Nenhuma função
daqui recebe texto de agente: só identificadores, números e caminhos conferidos.
What the router types into a window is fixed text with already validated identifiers;
the content goes into a `.md` file written by `escrita`, never into the line. No
function here takes agent text: only checked identifiers, numbers and paths.
"""
import re
from dataclasses import dataclass

from roteador.entrega import caminho_entrega
from roteador.leitura import tem_controle
from roteador.limpeza import linha_segura
from roteador.perfis import (
    PADRAO_DE_IDENTIFICADOR, PADRAO_DE_TAREFA, TAMANHO_MAXIMO_DO_PROMPT,
)
from roteador.plano import TAMANHO_MAXIMO_DA_TAREFA

PASTA_DAS_INSTRUCOES = ".orquestra/roteador"
PASTA_DAS_RESPOSTAS = ".orquestra/roteador/respostas"
PADRAO_DA_ENTRADA = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._/-]*")
LIMITE_DO_RELATORIO = 400

# O que fazer na rodada, por motivo; texto fixo do roteador.
# What to do in the round, by reason; fixed router text.
MOTIVOS = {
    "inicial": "Esta é a primeira rodada deste nó. Faça o que o seu papel manda para ele.",
    "tarefa_seguinte": (
        "A tarefa anterior desta faixa foi aceita. Esta é a próxima: faça o que o seu papel manda."
    ),
    "de_novo": (
        "O trabalho voltou a este nó depois de uma correção. Refaça o que o seu papel manda para ele."
    ),
    "volta": (
        "Esta tarefa voltou. Leia os relatórios abaixo, corrija o que eles apontam e entregue de novo."
    ),
    "pedido": (
        "Outro agente pediu a sua ajuda. Leia o pedido abaixo, faça o que o seu papel manda e "
        "grave o relatório pedido."
    ),
    "pedido_atendido": (
        "Os pedidos que você fez foram atendidos. Leia os relatórios abaixo e continue o seu trabalho."
    ),
    "consulta": (
        "Esta tarefa reprovou em seguida mais de uma vez. Leia o relatório abaixo e decida: se a causa "
        "não está clara, peça o Depurador no campo pedidos; senão, conclua e o executor corrige."
    ),
    "resposta": "O usuário respondeu. Leia a resposta abaixo e continue o seu trabalho.",
    "contrato": (
        "Um agente ficou bloqueado pelo contrato. Leia o relatório abaixo e ajuste o design.md."
    ),
    "testes": (
        "O contrato mudou por causa de um bloqueio. Leia o relatório abaixo e ajuste os testes de aceite."
    ),
    "conflito": (
        "Ao juntar as faixas, os arquivos listados abaixo ficaram em conflito. Resolva só eles e entregue."
    ),
    "reaberta": (
        "A janela anterior se perdeu. Leia os relatórios abaixo e retome o trabalho desta rodada do começo."
    ),
}
# Entradas padrão de cada nó, relativas à worktree do agente. Onde `spec.md`, `design.md` e
# `tasks.md` moram de fato é decisão do planejador (2d-6 e 2d-7); troque aqui quando ela vier.
# Default inputs of each node, relative to the agent's worktree. Where `spec.md`, `design.md`
# and `tasks.md` actually live is the planner's decision (2d-6 and 2d-7); change them here then.
ENTRADAS = {
    "spec": (), "contrato": ("spec.md",), "tarefas": ("spec.md", "design.md"),
    "testes-aceite": ("spec.md", "design.md"),
    "executor": ("spec.md", "design.md", "tasks.md"),
    "integracao": ("spec.md", "design.md", "tasks.md"),
    "conferencia": ("spec.md", "design.md", "tasks.md"),
    "revisao": ("spec.md", "design.md", "tasks.md"),
    "seguranca": ("spec.md", "design.md", "tasks.md"),
    "docstrings": ("tasks.md",), "documentacao": ("spec.md", "design.md", "tasks.md"),
    "pesquisa": (), "depuracao": ("spec.md", "design.md", "tasks.md"),
    "consulta": ("spec.md", "design.md", "tasks.md"),
}


class MensagemInvalida(ValueError):
    """Identificador, caminho ou motivo fora da regra / Identifier, path or reason out of the rule."""


def _conferir(campo, valor, padrao, maximo=None):
    if not isinstance(valor, str) or not padrao.fullmatch(valor) or (maximo and len(valor) > maximo):
        raise MensagemInvalida(f"{campo}: valor fora do padrão {padrao.pattern}")


@dataclass(frozen=True)
class Rodada:
    """Uma rodada de um agente num nó; todo campo é validado ao criar.
    One agent round at a node; every field is validated on creation."""

    issue: str
    no: str
    agente: str
    tarefa: str | None
    rodada: int

    def __post_init__(self):
        _conferir("issue", self.issue, PADRAO_DE_IDENTIFICADOR)
        _conferir("no", self.no, PADRAO_DE_IDENTIFICADOR)
        _conferir("agente", self.agente, PADRAO_DE_IDENTIFICADOR)
        if self.tarefa is not None:
            _conferir("tarefa", self.tarefa, PADRAO_DE_TAREFA, TAMANHO_MAXIMO_DA_TAREFA)
        if (not isinstance(self.rodada, int) or isinstance(self.rodada, bool)
                or not 1 <= self.rodada <= 99):
            raise MensagemInvalida("rodada: deve ser um inteiro de 1 a 99")

    @property
    def entrega(self):
        return caminho_entrega(self.no, self.agente, self.tarefa, self.rodada)

    @property
    def _base(self):
        return f"{self.no}-{self.agente}-{self.tarefa or 'issue'}-r{self.rodada}"


def entradas_do_no(no):
    """As entradas padrão do nó / The node's default inputs."""
    if no not in ENTRADAS:
        raise MensagemInvalida(f"nó sem entradas conhecidas: {no!r}")
    return ENTRADAS[no]


def arquivo_de_instrucao(r):
    return f"{PASTA_DAS_INSTRUCOES}/{r._base}.md"


def arquivo_de_erros(r, k):
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise MensagemInvalida("k: deve ser um inteiro a partir de 1")
    return f"{PASTA_DAS_INSTRUCOES}/{r._base}-erros-{k}.md"


def arquivo_de_faixa(r):
    return f"{PASTA_DAS_INSTRUCOES}/{r._base}-faixa.md"


def arquivo_de_resposta(r):
    return f"{PASTA_DAS_RESPOSTAS}/{r._base}.md"


def arquivo_do_gate(k):
    if not isinstance(k, int) or isinstance(k, bool) or k < 1:
        raise MensagemInvalida("k: deve ser um inteiro a partir de 1")
    return f"{PASTA_DAS_INSTRUCOES}/gate-r{k}.md"


def _linha(r, verbo, arquivo):
    linha = f"Leia {arquivo} e {verbo}. Grave a entrega em {r.entrega}."
    if len(linha) > TAMANHO_MAXIMO_DO_PROMPT:
        raise MensagemInvalida(f"a linha tem {len(linha)} caracteres; o máximo é {TAMANHO_MAXIMO_DO_PROMPT}")
    return linha


def prompt_inicial(r):
    return _linha(r, "siga as instrucoes", arquivo_de_instrucao(r))


def linha_de_continuacao(r):
    return _linha(r, "continue", arquivo_de_instrucao(r))


def linha_de_erros(r, k):
    return _linha(r, "continue", arquivo_de_erros(r, k))


def linha_de_resposta(r):
    return _linha(r, "continue", arquivo_de_resposta(r))


def _lista(itens, padrao=None, maximo=None):
    resultado = []
    for item in itens:
        if (not isinstance(item, str) or not item or tem_controle(item)
                or (padrao and not padrao.fullmatch(item)) or (maximo and len(item) > maximo)):
            raise MensagemInvalida("caminho vazio, com controle ou fora do padrão")
        if ".." in item.split("/"):
            raise MensagemInvalida("caminho com ..")
        resultado.append(item)
    return resultado


def instrucao(r, motivo, entradas, relatorios, conflitos=()):
    """O conteúdo do arquivo de instrução da rodada; nenhum texto de agente entra. Os arquivos em
    conflito vêm do git, de nomes que o agente escolhe: cada um passa por `linha_segura` (I8).
    The round's instruction file content; no agent text enters. The conflicting files come from
    git, from names the agent picks: each one goes through `linha_segura` (I8)."""
    if motivo not in MOTIVOS:
        raise MensagemInvalida(f"motivo desconhecido: {motivo!r}")
    partes = [
        "# Instruções do roteador", "", f"Issue: {r.issue}", f"Nó: {r.no}", f"Agente: {r.agente}",
    ]
    if r.tarefa:
        partes.append(f"Tarefa: {r.tarefa}")
    partes += [f"Rodada: {r.rodada}", "", "## O que fazer", MOTIVOS[motivo], "", "## Entradas"]
    partes += [f"- {item}" for item in _lista(entradas, PADRAO_DA_ENTRADA)] or ["- (nenhuma)"]
    partes += ["", "## Relatórios a ler"]
    partes += [f"- {item}" for item in _lista(relatorios, maximo=LIMITE_DO_RELATORIO)] or ["- (nenhum)"]
    if conflitos:
        partes += ["", "## Arquivos em conflito"] + [f"- {linha_segura(item, 200)}" for item in conflitos]
    partes += ["", "## Entrega", f"Grave a entrega, e só ela, em `{r.entrega}`. Não escolha outro nome.", ""]
    return "\n".join(partes)


def resposta(r, texto):
    """O arquivo com a resposta do usuário. O texto é do usuário, digitado no terminal do roteador;
    o cabeçalho diz de que rodada ele é, porque a linha digitada só cita este arquivo.
    The file with the user's answer. The text is the user's, typed in the router terminal; the
    header says which round it belongs to, because the typed line only cites this file."""
    partes = ["# Resposta do usuário", "", f"Issue: {r.issue}", f"Nó: {r.no}", f"Agente: {r.agente}"]
    if r.tarefa:
        partes.append(f"Tarefa: {r.tarefa}")
    partes += [
        f"Rodada: {r.rodada}", "", "## Resposta", str(texto).strip(), "", "## Entrega",
        f"Grave a entrega, e só ela, em `{r.entrega}`. Não escolha outro nome.", "",
    ]
    return "\n".join(partes)


def relatorio_do_gate(linhas):
    """O relatório do Gate que falhou. A saída vem de dentro da caixa: cada linha já chega limpa.
    The failed Gate report. The output comes from inside the jail: each line arrives cleaned."""
    corpo = ["# Saída do Gate", "", "O Gate (`audit --ci`) saiu com falha. O fim da saída:", ""]
    corpo += [f"    {linha}" for linha in linhas]
    return "\n".join([*corpo, "", "Corrija o que a saída aponta e entregue de novo.", ""])


def relatorio_de_faixa(problemas):
    """O relatório da conferência da faixa. Os problemas vêm do git, a partir de nomes de
    arquivo que o agente escolhe: cada um passa por `linha_segura` antes de entrar (I8).
    The lane check report. The problems come from git, built from file names the agent
    picks: each one goes through `linha_segura` before entering (I8)."""
    linhas = ["# Problemas na faixa", "", "O roteador conferiu o diff da faixa e achou:", ""]
    linhas += [f"- {linha_segura(problema, 200)}" for problema in problemas]
    linhas += ["", "Corrija na mesma worktree e entregue de novo.", ""]
    return "\n".join(linhas)
