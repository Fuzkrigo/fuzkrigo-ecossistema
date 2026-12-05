"""A issue inteira com os falsos (briefing 2d-4b, seção 1.7, `test_issue_inteira.py`).
The whole issue with the fakes (briefing 2d-4b, section 1.7, `test_issue_inteira.py`).

Duas faixas e quatro tarefas passam por todos os caminhos de `apoio_issue.py`. No fim, a sequência
de eventos gravada confere com a esperada e todas as janelas estão fechadas.
Two lanes and four tasks go through every path of `apoio_issue.py`. At the end, the recorded
event sequence matches the expected one and every window is closed.
"""
import unittest

from roteador.tests.apoio_issue import assinatura, montar
from roteador.tests.test_nucleo_basico import Base

# A sequência esperada, conferida à mão contra o fluxo (cada bloco é uma decisão do núcleo).
# The expected sequence, checked by hand against the flow (each block is a core decision).
ESPERADA = [
    # spec, com o pedido ao Pesquisador / spec, with the request to the Researcher
    'etapa etapa=spec',
    'abriu janela=analista-spec no=spec agente=analista-spec tarefa=None rodada=1',
    'entrega no=spec agente=analista-spec tarefa=None rodada=1 status=concluido',
    "pedido agente=analista-spec no=spec tarefa=None pedidos=['pesquisador']",
    'abriu janela=pesquisador@analista-spec no=pesquisa agente=pesquisador tarefa=None rodada=1',
    'entrega no=pesquisa agente=pesquisador tarefa=None rodada=1 status=concluido',
    'fechou janela=pesquisador@analista-spec agente=pesquisador',
    'digitou janela=analista-spec no=spec agente=analista-spec tarefa=None rodada=2',
    'entrega no=spec agente=analista-spec tarefa=None rodada=2 status=concluido',
    'fechou janela=analista-spec agente=analista-spec',
    # contrato e tarefas / contract and tasks
    'etapa etapa=contrato',
    'abriu janela=arquiteto no=contrato agente=arquiteto tarefa=None rodada=1',
    'entrega no=contrato agente=arquiteto tarefa=None rodada=1 status=concluido',
    'fechou janela=arquiteto agente=arquiteto',
    'etapa etapa=tarefas',
    'abriu janela=orquestrador no=tarefas agente=orquestrador tarefa=None rodada=1',
    'entrega no=tarefas agente=orquestrador tarefa=None rodada=1 status=concluido',
    # validação das faixas e testes de aceite / lane validation and acceptance tests
    'etapa etapa=validar-faixas',
    'plano tarefas=4 faixas=2',
    'pergunta titulo=Validar as faixas resposta=aprovar',
    'etapa etapa=testes-aceite',
    'abriu janela=qa no=testes-aceite agente=qa tarefa=None rodada=1',
    'entrega no=testes-aceite agente=qa tarefa=None rodada=1 status=concluido',
    # executores: uma entrega inválida na T-003 / executors: one invalid delivery on T-003
    'etapa etapa=executores',
    'abriu janela=executor-api no=executor agente=backend tarefa=T-001 rodada=1',
    'abriu janela=executor-tela no=executor agente=frontend tarefa=T-003 rodada=1',
    'entrega no=executor agente=backend tarefa=T-001 rodada=1 status=concluido',
    'digitou janela=executor-api no=executor agente=backend tarefa=T-002 rodada=1',
    'entrega_invalida janela=executor-tela no=executor tarefa=T-003 rodada=1 erros=1',
    'digitou janela=executor-tela no=executor agente=frontend tarefa=T-003 rodada=1',
    'entrega no=executor agente=frontend tarefa=T-003 rodada=1 status=concluido',
    'digitou janela=executor-tela no=executor agente=frontend tarefa=T-004 rodada=1',
    'entrega no=executor agente=backend tarefa=T-002 rodada=1 status=concluido',
    'entrega no=executor agente=frontend tarefa=T-004 rodada=1 status=concluido',
    # junção com conflito, resolvido pelo Integrador / join with a conflict, solved by the Integrator
    'etapa etapa=juncao',
    'juncao conflitos=1',
    'abriu janela=integrador no=integracao agente=integrador tarefa=None rodada=1',
    'entrega no=integracao agente=integrador tarefa=None rodada=1 status=concluido',
    'fechou janela=integrador agente=integrador',
    'juncao conflitos=0',
    # conferência reprova a T-002; a volta e a conferência de novo / conference rejects T-002; the give-back and conference again
    'etapa etapa=conferencia',
    'digitou janela=qa no=conferencia agente=qa tarefa=None rodada=2',
    'entrega no=conferencia agente=qa tarefa=None rodada=2 status=reprovado',
    'volta tarefa=T-002 volta=1 origem=conferencia',
    'etapa etapa=executores',
    'digitou janela=executor-api no=executor agente=backend tarefa=T-002 rodada=2',
    'entrega no=executor agente=backend tarefa=T-002 rodada=2 status=concluido',
    'etapa etapa=juncao',
    'juncao conflitos=0',
    'etapa etapa=conferencia',
    'digitou janela=qa no=conferencia agente=qa tarefa=None rodada=3',
    'entrega no=conferencia agente=qa tarefa=None rodada=3 status=aprovado',
    'fechou janela=executor-api agente=backend',
    'fechou janela=executor-tela agente=frontend',
    # revisão aprova; segurança reprova a T-003 (o executor da tela reabre) / review approves; security rejects T-003 (the lane executor reopens)
    'etapa etapa=revisao',
    'abriu janela=code-reviewer no=revisao agente=code-reviewer tarefa=None rodada=1',
    'entrega no=revisao agente=code-reviewer tarefa=None rodada=1 status=aprovado',
    'fechou janela=code-reviewer agente=code-reviewer',
    'etapa etapa=seguranca',
    'abriu janela=seguranca no=seguranca agente=seguranca tarefa=None rodada=1',
    'entrega no=seguranca agente=seguranca tarefa=None rodada=1 status=reprovado',
    'volta tarefa=T-003 volta=1 origem=seguranca',
    'etapa etapa=executores',
    'abriu janela=executor-tela no=executor agente=frontend tarefa=T-003 rodada=2',
    'entrega no=executor agente=frontend tarefa=T-003 rodada=2 status=concluido',
    # conferência, revisão e segurança aprovam / conference, review and security approve
    'etapa etapa=juncao',
    'juncao conflitos=0',
    'etapa etapa=conferencia',
    'digitou janela=qa no=conferencia agente=qa tarefa=None rodada=4',
    'entrega no=conferencia agente=qa tarefa=None rodada=4 status=aprovado',
    'fechou janela=executor-tela agente=frontend',
    'etapa etapa=revisao',
    'abriu janela=code-reviewer no=revisao agente=code-reviewer tarefa=None rodada=2',
    'entrega no=revisao agente=code-reviewer tarefa=None rodada=2 status=aprovado',
    'fechou janela=code-reviewer agente=code-reviewer',
    'etapa etapa=seguranca',
    'digitou janela=seguranca no=seguranca agente=seguranca tarefa=None rodada=2',
    'entrega no=seguranca agente=seguranca tarefa=None rodada=2 status=aprovado',
    'fechou janela=seguranca agente=seguranca',
    # docstrings, a pergunta da documentação, Gate e commits / docstrings, the documentation question, Gate and commits
    'etapa etapa=docstrings',
    'abriu janela=docstrings no=docstrings agente=docstrings tarefa=None rodada=1',
    'entrega no=docstrings agente=docstrings tarefa=None rodada=1 status=concluido',
    'fechou janela=docstrings agente=docstrings',
    'etapa etapa=documentacao',
    'pergunta titulo=Estrutura do projeto resposta=sim',
    'abriu janela=documentacao no=documentacao agente=documentacao tarefa=None rodada=1',
    'entrega no=documentacao agente=documentacao tarefa=None rodada=1 status=concluido',
    'fechou janela=documentacao agente=documentacao',
    'etapa etapa=gate',
    'gate codigo=0',
    'etapa etapa=commits',
    'pergunta titulo=Bloco de commit 1 de 2 resposta=executar',
    'commit bloco=0 acao=executar',
    'pergunta titulo=Bloco de commit 2 de 2 resposta=pular',
    'commit bloco=1 acao=pular',
    # fim: só o Orquestrador e o QA ainda estavam abertos / end: only the Orchestrator and the QA were still open
    'fechou janela=orquestrador agente=orquestrador',
    'fechou janela=qa agente=qa',
]


class IssueInteira(Base):
    def setUp(self):
        self.c = montar(self)
        self.resultado = self.c.roteador.rodar()
        self.eventos = self.c.eventos()

    def tipos(self, tipo, **campos):
        return [e for e in self.eventos if e["tipo"] == tipo and all(e.get(k) == v for k, v in campos.items())]

    def test_a_issue_termina_concluida_sem_pergunta_sobrando(self):
        self.assertEqual(self.resultado, "concluida")
        self.assertEqual(self.c.roteador.etapa, "fim")
        self.assertInterfaceSemSobras()

    def test_a_sequencia_de_eventos_confere_com_a_esperada(self):
        self.assertEqual(assinatura(self.eventos), ESPERADA)

    def test_todas_as_janelas_estao_fechadas(self):
        self.assertFalse(any(j["aberta"] for j in self.c.adaptador.janelas.values()))
        self.assertTrue(all(j["ident"] is None for j in self.c.roteador.dados["janelas"].values()))

    def test_cada_caminho_pedido_aconteceu(self):
        self.assertEqual(len(self.tipos("pedido", agente="analista-spec")), 1)
        self.assertEqual(len(self.tipos("entrega_invalida", tarefa="T-003")), 1)
        self.assertEqual(len(self.tipos("juncao", conflitos=1)), 1)
        self.assertEqual(len(self.tipos("entrega", no="conferencia", status="reprovado")), 1)
        self.assertEqual(len(self.tipos("entrega", no="seguranca", status="reprovado")), 1)
        self.assertEqual(len(self.tipos("pergunta", titulo="Estrutura do projeto")), 1)
        self.assertEqual([e["acao"] for e in self.tipos("commit")], ["executar", "pular"])

    def test_as_voltas_contam_so_as_reprovacoes(self):
        self.assertEqual(self.c.roteador.dados["voltas"], {"T-002": 1, "T-003": 1})

    def test_o_estado_em_disco_e_o_da_memoria_no_fim(self):
        self.assertEqual(self.c.estado.ler(), self.c.roteador.dados)
        self.assertEqual(self.c.roteador.dados["esperando"], [])
        self.assertEqual(self.c.roteador.dados["pedidos"], [])

    def test_toda_linha_digitada_e_toda_abertura_ficam_na_lista_segura(self):
        self.assertLinhasSeguras()

    def test_os_commits_executados_sao_so_os_autorizados(self):
        executados = [i[1] for i in self.c.git.log if i[0] == "commit"]
        self.assertEqual(executados, [self.c.git.blocos[0]])


if __name__ == "__main__":
    unittest.main()
