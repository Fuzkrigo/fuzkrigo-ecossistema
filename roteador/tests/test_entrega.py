"""Testes dos campos da entrega (briefing 2d-3, seção 1.4).
Tests for the delivery fields (briefing 2d-3, section 1.4).

Uma entrega válida por tipo de nó passa; para cada regra de campo há um caso que
reprova, conferindo o campo do erro. Arquivo, JSON e mensagens ficam em
`test_entrega_arquivo.py`.
A valid delivery for each node type passes; every field rule has a failing case,
checking the error's field. File, JSON and messages live in `test_entrega_arquivo.py`.
"""
import json
import os
import unittest

from roteador.tests.apoio import PODE_CRIAR_LINK
from roteador.tests.apoio_entrega import (
    DETALHES, LIMITE_DOS_DETALHES, CenarioDeEntrega, da_conferencia, do_executor, esperado,
    esperado_da_conferencia, reprovada, sem,
)

SEM_LINK = unittest.skipUnless(
    PODE_CRIAR_LINK,
    "criar link simbolico exige privilegio neste sistema / creating symlinks needs a privilege here",
)
# Categoria Cf: U+202E (inverte a direção), U+2066 a U+2069 (isolados), U+200B, U+FEFF e afins.
# Category Cf: U+202E (flips direction), U+2066 to U+2069 (isolates), U+200B, U+FEFF and the like.
INVISIVEIS = (
    0x202E, 0x2066, 0x2067, 0x2068, 0x2069, 0x200B, 0xFEFF, 0x200E, 0x200F, 0x200D,
    0x2060, 0x00AD, 0x061C, 0xE0041,
)
PEDIDO = ".orquestra/pedido-1.md"
PEDIDO_2 = ".orquestra/pedido-2.md"


def esperado_das_tarefas():
    return esperado(no="tarefas", agente="orquestrador", tarefa=None)


def das_tarefas(**mudancas):
    base = do_executor(no="tarefas", agente="orquestrador", tarefa=None, resumo="Plano pronto")
    return {**base, **mudancas}


class EntregasValidas(CenarioDeEntrega):
    def test_executor_concluido(self):
        self.assertValida(do_executor())

    def test_executor_bloqueado_com_detalhes(self):
        self.md()
        self.assertValida(do_executor(status="bloqueado", detalhes=DETALHES))

    def test_conferencia_reprovada_com_devolver_para(self):
        self.md()
        validada = self.assertValida(reprovada(), esperado_da_conferencia())
        self.assertEqual(validada["devolver_para"], ["T-001"])

    def test_pedido_de_pesquisador(self):
        self.md(PEDIDO)
        pedidos = [{"agente": "pesquisador", "detalhes": PEDIDO}]
        validada = self.assertValida(das_tarefas(pedidos=pedidos), esperado_das_tarefas())
        self.assertEqual(validada["pedidos"], pedidos)

    def test_pedido_de_depurador_vale_no_no_consulta(self):
        # D1 (2d-4b): só o nó `consulta`, que leva a tarefa, pede o Depurador.
        # D1 (2d-4b): only the `consulta` node, which carries the task, requests the Debugger.
        self.md(PEDIDO_2)
        pedidos = [{"agente": "depurador", "detalhes": PEDIDO_2}]
        consulta = do_executor(no="consulta", agente="orquestrador", pedidos=pedidos)
        validada = self.assertValida(consulta, esperado(no="consulta", agente="orquestrador"))
        self.assertEqual(validada["pedidos"], pedidos)

    def test_campos_opcionais_ausentes_valem_vazios(self):
        validada = self.assertValida(sem(do_executor(), "detalhes", "devolver_para", "pedidos"))
        self.assertEqual(
            (validada["detalhes"], validada["devolver_para"], validada["pedidos"]), (None, [], []),
        )

    def test_resumo_e_devolvido_sem_os_espacos_das_pontas(self):
        self.assertEqual(self.assertValida(do_executor(resumo="  feito  "))["resumo"], "feito")

    def test_resumo_de_200_caracteres_vale(self):
        self.assertValida(do_executor(resumo="x" * 200))

    def test_resumo_so_conta_depois_de_tirar_os_espacos(self):
        self.assertValida(do_executor(resumo="  " + "x" * 200 + "  "))

    def test_devolver_para_com_50_itens_vale(self):
        plano = frozenset(f"T-{n:03d}" for n in range(1, 61))
        itens = sorted(plano)[:50]
        self.md()
        self.assertValida(
            reprovada(devolver_para=itens), esperado(no="conferencia", agente="qa", tarefa=None, plano=plano),
        )

    def test_detalhes_de_exatamente_256_kib_vale(self):
        self.md(tamanho=LIMITE_DOS_DETALHES)
        self.assertValida(do_executor(detalhes=DETALHES))


class CamposObrigatorios(CenarioDeEntrega):
    def test_cada_campo_obrigatorio_faltando(self):
        for campo in ("issue", "no", "agente", "tarefa", "rodada", "status", "resumo"):
            with self.subTest(campo=campo):
                self.assertCampos(sem(do_executor(), campo), [campo])

    def test_campo_desconhecido(self):
        self.assertCampos(do_executor(extra="x"), ["extra"])


class CamposQueTemDeBaterComOEsperado(CenarioDeEntrega):
    def test_rodada_booleana_nao_vale(self):
        self.assertCampos(do_executor(rodada=True), ["rodada"])

    def test_rodada_de_outro_tipo_ou_valor(self):
        for valor in ("1", 2, 1.0, None, [1]):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(rodada=valor), ["rodada"])

    def test_issue_diferente_ou_de_outro_tipo(self):
        for valor in ("43", 42, None):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(issue=valor), ["issue"])

    def test_no_diferente_ou_de_outro_tipo(self):
        for valor in ("spec", 1, None):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(no=valor), ["no"])

    def test_agente_diferente_ou_de_outro_tipo(self):
        for valor in ("frontend", 1, None):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(agente=valor), ["agente"])

    def test_tarefa_diferente_ou_de_outro_tipo(self):
        for valor in ("T-013", 12, ["T-012"]):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(tarefa=valor), ["tarefa"])

    def test_tarefa_nula_quando_se_espera_uma(self):
        self.assertCampos(do_executor(tarefa=None), ["tarefa"])

    def test_tarefa_presente_quando_se_espera_nula(self):
        self.assertCampos(da_conferencia(tarefa="T-001"), ["tarefa"], esperado_da_conferencia())


class Status(CenarioDeEntrega):
    def test_status_de_outro_no(self):
        self.assertCampos(do_executor(status="aprovado"), ["status"])

    def test_status_do_no_de_veredito_no_executor_e_vice_versa(self):
        self.assertCampos(da_conferencia(status="concluido"), ["status"], esperado_da_conferencia())
        self.assertCampos(da_conferencia(status="bloqueado"), ["status"], esperado_da_conferencia())

    def test_status_de_outro_tipo_ou_vazio(self):
        for valor in (5, ["concluido"], "", None):
            with self.subTest(valor=valor):
                self.assertCampos(do_executor(status=valor), ["status"])

    def test_status_invalido_nao_espalha_erro_para_detalhes(self):
        self.assertCampos(do_executor(status="feito", detalhes=None, devolver_para=["T-001"]), ["status"])


class Resumo(CenarioDeEntrega):
    def test_resumo_recusado(self):
        casos = {
            "vazio": "", "so espaco": "   ", "201 caracteres": "x" * 201,
            "quebra de linha": "a\nb", "retorno de carro": "a\rb", "tabulacao": "a\tb",
            "c1": "a\u009bb", "escape": "a\x1b[31mb", "nulo": "a\x00b", "del": "a\x7fb",
            "quebra no fim": "abc\n", "separador de linha": "a\u2028b", "surrogate": "a\ud800b",
            "numero": 5, "nulo json": None, "lista": ["a"],
        }
        for nome, valor in casos.items():
            with self.subTest(caso=nome):
                self.assertCampos(do_executor(resumo=valor), ["resumo"])

    def test_resumo_com_caractere_invisivel(self):
        """Categoria Unicode Cf: inverte a direção do texto ou não aparece no terminal.
        Unicode category Cf: flips the text direction or does not show in the terminal."""
        for codigo in INVISIVEIS:
            with self.subTest(codigo=f"U+{codigo:04X}"):
                erros = self.assertCampos(do_executor(resumo="a" + chr(codigo) + "b"), ["resumo"])
                self.assertIn("caractere invisivel", erros[0].mensagem)

    def test_resumo_visivel_com_acento_seta_e_espaco_sem_quebra_vale(self):
        """A regra do Cf não pode pegar texto comum em português.
        The Cf rule must not catch ordinary Portuguese text."""
        self.assertValida(do_executor(resumo="Validação e conferência ok → pronto\u00a0agora"))


class Detalhes(CenarioDeEntrega):
    def criar_alvo(self, caminho):
        """Cria o arquivo-alvo, para a recusa vir da regra e não de "não existe".
        No Windows, nome que o sistema não aceita pula só a criação.
        Creates the target file, so the refusal comes from the rule, not "does not exist".
        On Windows, a name the system rejects skips only the creation."""
        destino = self.worktree / caminho
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text("x", encoding="utf-8")
        except OSError:
            if os.name != "nt":
                raise
            return False
        return True

    def test_cada_regra_textual_do_caminho_tem_prova_propria(self):
        casos = {
            "barra invertida": (".orquestra/..\\fora.md", "barra invertida"),
            "dois-pontos": (".orquestra/x:y.md", "dois-pontos"),
            "fora de .orquestra": ("docs/x.md", "deve ficar em .orquestra/"),
            "sem .md": (".orquestra/x.txt", "terminar em .md"),
            "201 caracteres": (".orquestra/" + "a" * 187 + ".md", "mais de 200 caracteres"),
        }
        for nome, (caminho, trecho) in casos.items():
            with self.subTest(caso=nome):
                criado = self.criar_alvo(caminho)
                if os.name != "nt":
                    self.assertTrue(criado and (self.worktree / caminho).is_file(), "alvo nao criado")
                erros = self.assertCampos(do_executor(detalhes=caminho), ["detalhes"])
                self.assertIn(trecho, erros[0].mensagem)

    def test_caminho_com_caractere_invisivel_mesmo_com_o_alvo_no_disco(self):
        for codigo in INVISIVEIS:
            with self.subTest(codigo=f"U+{codigo:04X}"):
                caminho = ".orquestra/x" + chr(codigo) + ".md"
                self.criar_alvo(caminho)
                erros = self.assertCampos(do_executor(detalhes=caminho), ["detalhes"])
                self.assertIn("caractere invisivel", erros[0].mensagem)

    def test_obrigatorio_em_bloqueado_e_precisa_de_voce(self):
        for status in ("bloqueado", "precisa_de_voce"):
            for detalhes in (None, "ausente"):
                with self.subTest(status=status, detalhes=detalhes):
                    dados = do_executor(status=status, detalhes=None)
                    if detalhes == "ausente":
                        dados = sem(dados, "detalhes")
                    self.assertCampos(dados, ["detalhes"])

    def test_obrigatorio_em_reprovado(self):
        self.assertCampos(
            da_conferencia(status="reprovado", devolver_para=["T-001"], detalhes=None),
            ["detalhes"], esperado_da_conferencia(),
        )

    def test_caminho_recusado(self):
        casos = {
            "com ..": ".orquestra/../x.md", "com .. no meio": ".orquestra/a/../b.md",
            "absoluto": "/etc/x.md", "unidade do windows": "C:/x.md", "barra invertida": ".orquestra\\x.md",
            "com dois-pontos": ".orquestra/x:y.md", "fora de .orquestra": "docs/x.md",
            "prefixo parecido": ".orquestrax/x.md", "so a pasta": ".orquestra/",
            "sem .md": ".orquestra/x.txt", "segmento .": ".orquestra/./x.md",
            "segmento vazio": ".orquestra//x.md", "com quebra de linha": ".orquestra/x\n.md",
            "com nulo": ".orquestra/x\x00.md", "com c1": ".orquestra/x\u009b.md",
            "201 caracteres": ".orquestra/" + "a" * 186 + ".md", "numero": 5, "lista": [DETALHES],
            "vazio": "",
        }
        self.md(".orquestra/x.md")
        for nome, valor in casos.items():
            with self.subTest(caso=nome):
                self.assertCampos(do_executor(detalhes=valor), ["detalhes"])

    def test_ponto_ponto_recusado_mesmo_quando_o_alvo_existe(self):
        """Sem a regra do `..`, o caminho passaria pelo disco e escaparia da pasta.
        Without the `..` rule, the path would pass through the disk and escape the folder."""
        (self.worktree / ".orquestra").mkdir()
        (self.worktree / "fora-da-pasta.md").write_text("x", encoding="utf-8")
        (self.fora / "x.md").write_text("x", encoding="utf-8")
        for caminho in (".orquestra/../fora-da-pasta.md", ".orquestra/../../fora/x.md"):
            with self.subTest(caminho=caminho):
                self.assertCampos(do_executor(detalhes=caminho), ["detalhes"])

    def test_caminho_de_200_caracteres_vale(self):
        caminho = ".orquestra/" + "a" * 186 + ".md"
        self.assertEqual(len(caminho), 200)
        self.md(caminho)
        self.assertValida(do_executor(detalhes=caminho))

    def test_arquivo_inexistente(self):
        self.assertCampos(do_executor(detalhes=DETALHES), ["detalhes"])

    def test_pasta_com_nome_de_md(self):
        (self.worktree / DETALHES).mkdir(parents=True)
        self.assertCampos(do_executor(detalhes=DETALHES), ["detalhes"])

    def test_maior_que_256_kib(self):
        self.md(tamanho=LIMITE_DOS_DETALHES + 1)
        self.assertCampos(do_executor(detalhes=DETALHES), ["detalhes"])

    @SEM_LINK
    def test_link_simbolico_no_meio_do_caminho(self):
        (self.fora / "x.md").write_text("x", encoding="utf-8")
        (self.worktree / ".orquestra").mkdir()
        (self.worktree / ".orquestra" / "sub").symlink_to(self.fora, target_is_directory=True)
        self.assertCampos(do_executor(detalhes=".orquestra/sub/x.md"), ["detalhes"])

    @SEM_LINK
    def test_link_simbolico_no_arquivo(self):
        (self.fora / "x.md").write_text("x", encoding="utf-8")
        (self.worktree / ".orquestra").mkdir()
        (self.worktree / ".orquestra" / "x.md").symlink_to(self.fora / "x.md")
        self.assertCampos(do_executor(detalhes=".orquestra/x.md"), ["detalhes"])


class DevolverPara(CenarioDeEntrega):
    def setUp(self):
        super().setUp()
        self.md()

    def recusa(self, dados, plano=None):
        extra = {} if plano is None else {"plano": plano}
        esp = esperado(no="conferencia", agente="qa", tarefa=None, **extra)
        self.assertCampos(dados, ["devolver_para"], esp)

    def test_em_aprovado(self):
        self.recusa(da_conferencia(devolver_para=["T-001"]))

    def test_em_precisa_de_voce(self):
        self.recusa(da_conferencia(status="precisa_de_voce", detalhes=DETALHES, devolver_para=["T-001"]))

    def test_vazio_em_reprovado(self):
        self.recusa(reprovada(devolver_para=[]))

    def test_ausente_em_reprovado(self):
        self.recusa(sem(reprovada(), "devolver_para"))

    def test_tarefa_fora_do_plano(self):
        self.recusa(reprovada(devolver_para=["T-099"]))

    def test_item_repetido(self):
        self.recusa(reprovada(devolver_para=["T-001", "T-001"]))

    def test_item_que_nao_casa_o_padrao(self):
        for item in ("T-1", "t-001", "T-001 ", "x", 5, None, "T-001\n"):
            with self.subTest(item=item):
                self.recusa(reprovada(devolver_para=[item]))

    def test_digitos_nao_ascii_nao_formam_tarefa(self):
        """Mesmo no plano, T- com dígitos árabes não casa o padrão ([0-9], não \\d).
        Even in the plan, T- with Arabic digits does not match the pattern ([0-9], not \\d)."""
        arabes = "T-\u0661\u0662\u0663"
        self.recusa(reprovada(devolver_para=[arabes]), frozenset({"T-001", arabes}))

    def test_mais_de_50_itens(self):
        plano = frozenset(f"T-{n:03d}" for n in range(1, 61))
        self.recusa(reprovada(devolver_para=sorted(plano)[:51]), plano)

    def test_que_nao_e_lista(self):
        self.recusa(reprovada(devolver_para="T-001"))

    def test_plano_vazio_nao_aceita_devolucao(self):
        self.recusa(reprovada(devolver_para=["T-001"]), frozenset())


class Pedidos(CenarioDeEntrega):
    def setUp(self):
        super().setUp()
        self.md(PEDIDO)
        self.md(PEDIDO_2)

    def recusa(self, pedidos, campos, dados=None, esp=None):
        base = dados or das_tarefas()
        self.assertCampos({**base, "pedidos": pedidos}, campos, esp or esperado_das_tarefas())

    def test_agente_que_o_no_nao_permite(self):
        pedido = [{"agente": "depurador", "detalhes": PEDIDO}]
        self.recusa(pedido, ["pedidos[0].agente"], do_executor(), esperado())

    def test_o_no_tarefas_nao_pede_o_depurador(self):
        # D1 (2d-4b): o Orquestrador no `tarefas` não tem tarefa para passar ao `depuracao`.
        # D1 (2d-4b): the Orchestrator at `tarefas` has no task to pass to `depuracao`.
        self.md(PEDIDO)
        self.recusa([{"agente": "depurador", "detalhes": PEDIDO}], ["pedidos[0].agente"])

    def test_no_que_nao_permite_pedido_nenhum(self):
        pedido = [{"agente": "pesquisador", "detalhes": PEDIDO}]
        self.recusa(pedido, ["pedidos[0].agente"], da_conferencia(), esperado_da_conferencia())

    def test_agente_que_nao_e_pesquisador_nem_depurador(self):
        self.recusa([{"agente": "qa", "detalhes": PEDIDO}], ["pedidos[0].agente"])

    def test_tres_pedidos(self):
        item = {"agente": "pesquisador", "detalhes": PEDIDO}
        self.recusa([item, {**item, "agente": "depurador"}, item], ["pedidos"])

    def test_pedido_repetido(self):
        item = {"agente": "pesquisador", "detalhes": PEDIDO}
        self.recusa([item, {**item, "detalhes": PEDIDO_2}], ["pedidos[1].agente"])

    def test_chave_a_mais(self):
        self.recusa([{"agente": "pesquisador", "detalhes": PEDIDO, "x": 1}], ["pedidos[0]"])

    def test_chave_faltando(self):
        self.recusa([{"agente": "pesquisador"}], ["pedidos[0]"])
        self.recusa([{"detalhes": PEDIDO}], ["pedidos[0]"])

    def test_pedido_que_nao_e_objeto(self):
        self.recusa(["pesquisador"], ["pedidos[0]"])

    def test_pedidos_que_nao_e_lista(self):
        self.recusa({"agente": "pesquisador", "detalhes": PEDIDO}, ["pedidos"])

    def test_agente_do_pedido_que_nao_e_texto(self):
        self.recusa([{"agente": ["pesquisador"], "detalhes": PEDIDO}], ["pedidos[0].agente"])

    def test_detalhes_do_pedido_segue_as_regras_de_caminho(self):
        for caminho in (".orquestra/../x.md", "/etc/x.md", ".orquestra/falta.md", ".orquestra/x.txt", None):
            with self.subTest(caminho=caminho):
                self.recusa([{"agente": "pesquisador", "detalhes": caminho}], ["pedidos[0].detalhes"])

    def test_detalhes_do_pedido_com_caractere_invisivel(self):
        caminho = ".orquestra/pedido\u202e.md"
        self.md(caminho)
        self.recusa([{"agente": "pesquisador", "detalhes": caminho}], ["pedidos[0].detalhes"])

    def test_erro_no_detalhes_do_segundo_pedido_aponta_o_indice(self):
        # Nenhum nó pede dois agentes diferentes (D1): o segundo pedido repete o agente, e o erro
        # dos detalhes vem com o índice dele.
        # No node requests two different agents (D1): the second request repeats the agent, and
        # the details error comes with its index.
        pedidos = [
            {"agente": "pesquisador", "detalhes": PEDIDO},
            {"agente": "pesquisador", "detalhes": ".orquestra/falta.md"},
        ]
        self.recusa(pedidos, ["pedidos[1].agente", "pedidos[1].detalhes"])


if __name__ == "__main__":
    unittest.main()
