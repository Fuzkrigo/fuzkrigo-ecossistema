"""Testes dos nós que recebem entrega (briefing 2d-3, seção 1.2).
Tests for the nodes that receive a delivery (briefing 2d-3, section 1.2).

O `nos.toml` do repositório tem de carregar com a tabela do briefing; cada regra
do carregador tem um caso que reprova, com o arquivo escrito num diretório
temporário.
The repository `nos.toml` must load with the briefing table; every loader rule
has a case that fails, with the file written to a temporary directory.
"""
import dataclasses
import tempfile
import unittest
from pathlib import Path

from roteador import catalogo, nos
from roteador.tests.apoio import RAIZ, dados_dos_nos, gravar_nos

CATALOGO = catalogo.carregar(RAIZ)

CONCLUIDO = ("concluido", "precisa_de_voce")
COM_BLOQUEIO = ("concluido", "bloqueado", "precisa_de_voce")
VEREDITO = ("aprovado", "reprovado", "precisa_de_voce")

# nó: (agentes, status, tarefa, pedidos) / node: (agents, status, task, requests)
ESPERADO = {
    "spec": (("analista-spec",), CONCLUIDO, False, ("pesquisador",)),
    "contrato": (("arquiteto",), CONCLUIDO, False, ("pesquisador",)),
    "tarefas": (("orquestrador",), CONCLUIDO, False, ("pesquisador",)),
    "testes-aceite": (("qa",), CONCLUIDO, False, ("pesquisador",)),
    "executor": (("frontend", "backend", "dados"), COM_BLOQUEIO, True, ("pesquisador",)),
    "integracao": (("integrador",), COM_BLOQUEIO, False, ()),
    "conferencia": (("qa",), VEREDITO, False, ()),
    "revisao": (("code-reviewer",), VEREDITO, False, ()),
    "seguranca": (("seguranca",), VEREDITO, False, ("pesquisador",)),
    "docstrings": (("docstrings",), CONCLUIDO, False, ()),
    "documentacao": (("documentacao",), CONCLUIDO, False, ("pesquisador",)),
    "depuracao": (("depurador",), CONCLUIDO, True, ("pesquisador",)),
    "pesquisa": (("pesquisador",), CONCLUIDO, False, ()),
    # D1 (2d-4b): a consulta do Orquestrador tem tarefa e é quem pede o Depurador.
    # D1 (2d-4b): the Orchestrator consultation has a task and is who requests the Debugger.
    "consulta": (("orquestrador",), CONCLUIDO, True, ("depurador",)),
}


class NosDoRepositorio(unittest.TestCase):
    """O arquivo real / The real file."""

    def test_carrega_os_catorze_nos_da_tabela(self):
        carregados = nos.carregar(RAIZ, CATALOGO)
        self.assertEqual(set(carregados), set(ESPERADO))

    def test_cada_no_bate_com_a_tabela_do_briefing(self):
        carregados = nos.carregar(RAIZ, CATALOGO)
        for nome, (agentes, status, tarefa, pedidos) in ESPERADO.items():
            with self.subTest(no=nome):
                no = carregados[nome]
                self.assertEqual(no.nome, nome)
                self.assertEqual(no.agentes, agentes)
                self.assertEqual(no.status, status)
                self.assertIs(no.tarefa, tarefa)
                self.assertEqual(no.pedidos, pedidos)

    def test_todo_agente_do_catalogo_menos_o_gerente_esta_em_algum_no(self):
        carregados = nos.carregar(RAIZ, CATALOGO)
        usados = {agente for no in carregados.values() for agente in no.agentes}
        self.assertEqual(set(CATALOGO) - usados, {"project-manager"})

    def test_no_e_imutavel(self):
        no = nos.carregar(RAIZ, CATALOGO)["spec"]
        with self.assertRaises(dataclasses.FrozenInstanceError):
            no.tarefa = True


class RegrasDoCarregador(unittest.TestCase):
    """Cada regra tem um caso que reprova / Every rule has a failing case."""

    def carregar(self, dados):
        with tempfile.TemporaryDirectory() as pasta:
            return nos.carregar(gravar_nos(pasta, dados), CATALOGO)

    def recusa(self, dados, *trechos):
        with self.assertRaises(nos.NosInvalidos) as contexto:
            self.carregar(dados)
        for trecho in trechos:
            self.assertIn(trecho, str(contexto.exception))

    def alterado(self, nome="executor", **campos):
        dados = dados_dos_nos()
        dados["nos"][nome].update(campos)
        return dados

    def test_o_arquivo_sem_alteracao_carrega(self):
        self.assertEqual(len(self.carregar(dados_dos_nos())), 14)

    def test_nome_de_no_fora_da_regra(self):
        for nome in ("testes_aceite", "-spec", "", "a" * 33, "no com espaco", "nó"):
            with self.subTest(nome=nome):
                dados = dados_dos_nos()
                dados["nos"][nome] = dados["nos"].pop("spec")
                self.recusa(dados, "nome de nó")

    def test_nome_de_no_com_32_caracteres_vale(self):
        dados = dados_dos_nos()
        dados["nos"]["a" * 32] = dados["nos"].pop("spec")
        self.assertIn("a" * 32, self.carregar(dados))

    def test_chave_desconhecida(self):
        self.recusa(self.alterado(extra="x"), "executor", "extra", "chave desconhecida")

    def test_chave_faltando_uma_por_uma(self):
        for campo in ("agentes", "status", "tarefa", "pedidos"):
            with self.subTest(campo=campo):
                dados = dados_dos_nos()
                del dados["nos"]["executor"][campo]
                self.recusa(dados, "executor", campo, "chave faltando")

    def test_agente_fora_do_catalogo(self):
        self.recusa(self.alterado(agentes=["fantasma"]), "executor", "agentes", "fantasma")

    def test_agentes_vazio_ou_repetido_ou_nao_textos(self):
        for valor in ([], ["qa", "qa"], "qa", [1]):
            with self.subTest(valor=valor):
                self.recusa(self.alterado("conferencia", agentes=valor), "agentes")

    def test_status_fora_do_conjunto(self):
        self.recusa(self.alterado(status=["feito"]), "executor", "status", "feito")

    def test_status_vazio_ou_repetido_ou_nao_textos(self):
        for valor in ([], ["concluido", "concluido"], "concluido", [1]):
            with self.subTest(valor=valor):
                self.recusa(self.alterado(status=valor), "status")

    def test_pedido_fora_de_pesquisador_e_depurador(self):
        self.recusa(self.alterado(pedidos=["qa"]), "executor", "pedidos", "qa")

    def test_pedidos_repetido_ou_nao_textos(self):
        for valor in (["pesquisador", "pesquisador"], "pesquisador", [1]):
            with self.subTest(valor=valor):
                self.recusa(self.alterado(pedidos=valor), "pedidos")

    def test_tarefa_que_nao_e_booleano(self):
        for valor in ("sim", 1, 0, [True]):
            with self.subTest(valor=valor):
                self.recusa(self.alterado(tarefa=valor), "executor", "tarefa", "booleano")

    def test_bloco_desconhecido_no_topo(self):
        dados = dados_dos_nos()
        dados["extra"] = {}
        self.recusa(dados, "bloco desconhecido")

    def test_sem_o_bloco_nos(self):
        with tempfile.TemporaryDirectory() as pasta:
            (Path(pasta) / "roteador").mkdir()
            (Path(pasta) / "roteador" / "nos.toml").write_text("", encoding="utf-8")
            with self.assertRaises(nos.NosInvalidos) as contexto:
                nos.carregar(Path(pasta), CATALOGO)
        self.assertIn("[nos.<nome>]", str(contexto.exception))

    def test_arquivo_ausente(self):
        with tempfile.TemporaryDirectory() as pasta:
            with self.assertRaises(nos.NosInvalidos) as contexto:
                nos.carregar(Path(pasta), CATALOGO)
        self.assertIn("ilegível", str(contexto.exception))

    def test_toml_quebrado(self):
        with tempfile.TemporaryDirectory() as pasta:
            (Path(pasta) / "roteador").mkdir()
            (Path(pasta) / "roteador" / "nos.toml").write_text("[nos.x\n", encoding="utf-8")
            with self.assertRaises(nos.NosInvalidos) as contexto:
                nos.carregar(Path(pasta), CATALOGO)
        self.assertIn("TOML inválido", str(contexto.exception))


if __name__ == "__main__":
    unittest.main()
