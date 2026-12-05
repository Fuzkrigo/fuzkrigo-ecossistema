"""A issue inteira dos testes de 2d-4b: duas faixas, quatro tarefas, todos os caminhos.
The whole issue of the 2d-4b tests: two lanes, four tasks, every path.

Sem casos próprios: `test_issue_inteira.py` confere o resultado e `test_retomada.py` corta a
mesma issue em cada passo. Os caminhos que ela percorre:
No cases of its own: `test_issue_inteira.py` checks the result and `test_retomada.py` cuts the
same issue at every step. The paths it walks through:

- pedido de pesquisador no `spec` / researcher request at `spec`;
- entrega inválida do executor da T-003 / invalid delivery from the T-003 executor;
- conflito na junção, resolvido pelo Integrador / join conflict, solved by the Integrator;
- reprovação da conferência (T-002) e da segurança (T-003) / conference (T-002) and security (T-003) rejections;
- a pergunta da documentação, respondida "sim" / the documentation question, answered "yes";
- commits: executar e pular / commits: execute and skip.
"""
from roteador.tests.falsos import Cenario, bloco, com_detalhes, invalida, ok, pede, plano_de_quatro

ROTEIRO = {
    ("spec", "analista-spec", None, 1): pede("pesquisador"),
    ("pesquisa", "pesquisador", None, 1): com_detalhes(),
    ("executor", "frontend", "T-003", 1): [invalida("{x"), ok()],
    ("conferencia", "qa", None, 2): ok(status="reprovado", devolver_para=["T-002"]),
    ("seguranca", "seguranca", None, 1): ok(status="reprovado", devolver_para=["T-003"]),
}
RESPOSTAS = [
    ("Estrutura do projeto", "sim"),
    ("Bloco de commit", "executar"),
    ("Bloco de commit", "pular"),
]


def montar(teste):
    """O `Cenario` da issue inteira, pronto para rodar / The whole-issue `Cenario`, ready to run."""
    cenario = Cenario(teste, plano=plano_de_quatro(), roteiro=ROTEIRO, respostas=RESPOSTAS)
    cenario.git.conflitos = [["src/b.py"], []]
    cenario.git.blocos = [
        bloco("test: testes de aceite", "git add tests", "git commit -m test"),
        bloco("feat: T-001 a T-004", "git add src web", "git commit -m feat"),
    ]
    return cenario


def assinatura(eventos):
    """Os eventos sem o momento (que depende do relógio) e sem o resumo, um texto por evento.
    The events without the moment (which depends on the clock) and the summary, one text each."""
    return [
        " ".join([evento["tipo"], *(f"{chave}={valor}" for chave, valor in evento.items()
                                     if chave not in ("tipo", "momento", "resumo"))])
        for evento in eventos
    ]


def passos_ate_o_fim(cenario, maximo=5000):
    """Roda `passo` até a issue acabar e conta quantos foram / Runs `passo` to the end, counting them."""
    for contados in range(maximo):
        if not cenario.roteador.passo():
            return contados
    raise AssertionError(f"a issue não terminou em {maximo} passos")
