"""Testes do estado da issue (briefing 2d-4, seção 1.2; invariante I7).
Tests for the issue state (briefing 2d-4, section 1.2; invariant I7).

Todo teste usa um `XDG_STATE_HOME` temporário: nada toca o `~/.local/state` real.
Every test uses a temporary `XDG_STATE_HOME`: nothing touches the real `~/.local/state`.
"""
import copy
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from roteador import estado
from roteador.tests.apoio import PODE_CRIAR_LINK

SEM_LINK = unittest.skipUnless(
    PODE_CRIAR_LINK,
    "criar link simbolico exige privilegio neste sistema / creating symlinks needs a privilege here",
)


class _Cenario(unittest.TestCase):
    def setUp(self):
        self._pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self._pasta.cleanup)
        base = Path(self._pasta.name).resolve()
        self.home = base / "home"
        self.worktree = base / "worktree"
        self.xdg = base / "xdg"
        for pasta in (self.home, self.worktree, self.xdg):
            pasta.mkdir()

    def abrir(self, **mudancas):
        argumentos = {
            "repo": "fuzkrigo-ecossistema", "issue": "42", "worktree": self.worktree,
            "home": self.home, "xdg_state_home": str(self.xdg),
        }
        return estado.Estado.abrir(**{**argumentos, **mudancas})

    def novo(self, e=None):
        return (e or self.abrir()).novo(self.worktree)


class Pasta(_Cenario):
    def test_pasta_fica_em_xdg_repo_issue(self):
        self.assertEqual(self.abrir().pasta, self.xdg / "fuzkrigo-roteador" / "fuzkrigo-ecossistema" / "42")

    def test_sem_xdg_usa_local_state_do_home(self):
        e = self.abrir(xdg_state_home=None)
        self.assertEqual(e.pasta, self.home / ".local/state/fuzkrigo-roteador/fuzkrigo-ecossistema/42")

    @unittest.skipIf(sys.platform == "win32", "modo POSIX / POSIX mode")
    def test_pasta_nasce_com_modo_0o700(self):
        e = self.abrir()
        self.assertEqual(stat.S_IMODE(e.pasta.stat().st_mode), 0o700)

    def test_repo_e_issue_fora_do_padrao_recusam(self):
        for campo, valor in (("repo", "../x"), ("repo", ""), ("issue", "a/b"), ("issue", "4 2"), ("issue", 42)):
            with self.subTest(campo=campo, valor=valor):
                with self.assertRaises(estado.EstadoRecusado):
                    self.abrir(**{campo: valor})

    def test_pasta_dentro_da_worktree_recusa(self):
        with self.assertRaises(estado.EstadoRecusado):
            self.abrir(xdg_state_home=str(self.worktree / "estado"))

    def test_pasta_igual_a_worktree_recusa(self):
        with self.assertRaises(estado.EstadoRecusado):
            self.abrir(worktree=self.xdg / "fuzkrigo-roteador" / "fuzkrigo-ecossistema" / "42")

    def test_pasta_dentro_de_pasta_de_agente_recusa(self):
        for oculta in (".claude", ".codex", ".gemini"):
            with self.subTest(oculta=oculta):
                with self.assertRaises(estado.EstadoRecusado):
                    self.abrir(xdg_state_home=str(self.home / oculta / "estado"))

    @SEM_LINK
    def test_pasta_que_resolve_para_dentro_da_worktree_recusa(self):
        os.symlink(self.worktree, self.xdg / "atalho")
        with self.assertRaises(estado.EstadoRecusado):
            self.abrir(xdg_state_home=str(self.xdg / "atalho"))

    def test_conferir_worktree_de_faixa_recusa_a_que_contem_o_estado(self):
        e = self.abrir()
        with self.assertRaises(estado.EstadoRecusado):
            e.conferir_worktree(self.xdg)
        e.conferir_worktree(self.home / "outra")


class LeituraEGravacao(_Cenario):
    def test_sem_arquivo_ler_devolve_none(self):
        self.assertIsNone(self.abrir().ler())

    def test_grava_le_e_confere_igual(self):
        e = self.abrir()
        dados = self.novo(e)
        dados["voltas"] = {"T-001": 2}
        dados["parada"] = "porque sim"
        e.gravar(dados)
        self.assertEqual(e.ler(), dados)

    def test_estado_novo_e_valido_e_leva_a_versao_1(self):
        dados = self.novo()
        self.assertEqual(dados["versao"], 1)
        self.assertEqual(dados["issue"], "42")
        self.assertEqual(dados["worktree"], str(self.worktree))

    def test_gravacao_e_atomica_o_corte_no_meio_deixa_o_anterior(self):
        e = self.abrir()
        antigo = self.novo(e)
        e.gravar(antigo)
        novo = copy.deepcopy(antigo)
        novo["etapa"] = "contrato"
        with mock.patch.object(estado.os, "fsync", side_effect=OSError("corte")):
            with self.assertRaises(OSError):
                e.gravar(novo)
        self.assertEqual(e.ler(), antigo)
        self.assertEqual([p.name for p in e.pasta.glob("*.tmp")], [])

    def test_gravar_estado_invalido_nao_toca_o_arquivo(self):
        e = self.abrir()
        antigo = self.novo(e)
        e.gravar(antigo)
        ruim = {**antigo, "voltas": "muitas"}
        with self.assertRaises(estado.EstadoInvalido):
            e.gravar(ruim)
        self.assertEqual(e.ler(), antigo)

    def _gravar_cru(self, e, dados):
        (e.pasta / "estado.json").write_text(json.dumps(dados), encoding="utf-8")

    def _recusa(self, mudanca, campo):
        e = self.abrir()
        dados = mudanca(self.novo(e))
        self._gravar_cru(e, dados)
        with self.assertRaises(estado.EstadoInvalido) as contexto:
            e.ler()
        self.assertIn(campo, str(contexto.exception))

    def test_versao_diferente_diz_o_campo(self):
        self._recusa(lambda d: {**d, "versao": 2}, "versao")

    def test_versao_booleana_nao_vale(self):
        self._recusa(lambda d: {**d, "versao": True}, "versao")

    def test_chave_desconhecida_diz_o_campo(self):
        self._recusa(lambda d: {**d, "intrusa": 1}, "intrusa")

    def test_chave_faltando_diz_o_campo(self):
        self._recusa(lambda d: {k: v for k, v in d.items() if k != "voltas"}, "voltas")

    def test_tipo_errado_no_topo_diz_o_campo(self):
        self._recusa(lambda d: {**d, "esperando": "nada"}, "esperando")

    def test_tipo_errado_aninhado_diz_o_caminho(self):
        self._recusa(lambda d: {**d, "voltas": {"T-001": "tres"}}, "voltas")

    def test_janela_com_chave_a_mais_diz_o_campo(self):
        janela = {
            "agente": "qa", "no": "conferencia", "tarefa": None, "faixa": None,
            "worktree": "/x", "ident": "i", "sessao": None, "momento": 1.0, "sobra": 1,
        }
        self._recusa(lambda d: {**d, "janelas": {"qa": janela}}, "sobra")

    def test_estado_novo_nao_tem_bloqueio_nem_fila_de_bloqueios(self):
        dados = self.novo()
        self.assertIsNone(dados["bloqueio"])
        self.assertEqual(dados["fila_de_bloqueios"], [])

    def test_bloqueio_em_andamento_e_fila_de_bloqueios_gravam_e_leem_iguais(self):
        e = self.abrir()
        dados = self.novo(e)
        primeiro = {"agente": "backend", "no": "executor", "tarefa": "T-001", "faixa": "api",
                    "janela": "executor-api", "relatorio": "/x/a.md", "fase": "contrato"}
        segundo = {**primeiro, "agente": "frontend", "tarefa": "T-003", "faixa": "tela",
                   "janela": "executor-tela", "relatorio": "/x/b.md"}
        dados["bloqueio"], dados["fila_de_bloqueios"] = primeiro, [segundo]
        e.gravar(dados)
        self.assertEqual(e.ler(), dados)

    def test_item_da_fila_de_bloqueios_com_chave_faltando_diz_o_caminho(self):
        self._recusa(lambda d: {**d, "fila_de_bloqueios": [{"agente": "backend"}]}, "fila_de_bloqueios[0].no")

    def test_item_da_fila_de_bloqueios_com_tipo_errado_diz_o_caminho(self):
        item = {"agente": "backend", "no": "executor", "tarefa": "T-001", "faixa": "api",
                "janela": "executor-api", "relatorio": "/x/a.md", "fase": 3}
        self._recusa(lambda d: {**d, "fila_de_bloqueios": [item]}, "fila_de_bloqueios[0].fase")

    def test_fila_de_bloqueios_que_nao_e_lista_diz_o_campo(self):
        self._recusa(lambda d: {**d, "fila_de_bloqueios": "nada"}, "fila_de_bloqueios")

    def test_estado_sem_fila_de_bloqueios_diz_o_campo(self):
        self._recusa(lambda d: {k: v for k, v in d.items() if k != "fila_de_bloqueios"}, "fila_de_bloqueios")

    def test_json_quebrado_e_invalido(self):
        e = self.abrir()
        (e.pasta / "estado.json").write_text("{nao e json", encoding="utf-8")
        with self.assertRaises(estado.EstadoInvalido):
            e.ler()

    def test_topo_que_nao_e_objeto_e_invalido(self):
        e = self.abrir()
        (e.pasta / "estado.json").write_text("[1]", encoding="utf-8")
        with self.assertRaises(estado.EstadoInvalido):
            e.ler()


class Trava(_Cenario):
    def test_travar_grava_o_pid_e_destravar_apaga(self):
        e = self.abrir()
        e.travar()
        self.assertEqual((e.pasta / "trava").read_text(encoding="utf-8").strip(), str(os.getpid()))
        e.destravar()
        self.assertFalse((e.pasta / "trava").exists())
        e.travar()
        e.destravar()

    def test_trava_existente_recusa_dizendo_o_pid(self):
        e = self.abrir()
        (e.pasta / "trava").write_text("4242\n", encoding="utf-8")
        with self.assertRaises(estado.EstadoRecusado) as contexto:
            e.travar()
        self.assertIn("4242", str(contexto.exception))
        self.assertTrue((e.pasta / "trava").exists())

    def test_destravar_sem_trava_nao_falha(self):
        self.abrir().destravar()


class Eventos(_Cenario):
    def _linhas(self, e):
        texto = (e.pasta / "eventos.jsonl").read_text(encoding="utf-8")
        return [json.loads(linha) for linha in texto.splitlines()]

    def test_um_evento_por_linha_so_acrescentando(self):
        e = self.abrir()
        e.evento(1.5, "etapa", etapa="spec")
        e.evento(2.5, "abriu", agente="qa", tarefa=None, rodada=1)
        self.assertEqual(self._linhas(e), [
            {"momento": 1.5, "tipo": "etapa", "etapa": "spec"},
            {"momento": 2.5, "tipo": "abriu", "agente": "qa", "tarefa": None, "rodada": 1},
        ])

    def test_resumo_hostil_sai_limpo_e_em_uma_linha(self):
        e = self.abrir()
        e.evento(1.0, "entrega", resumo="\x1b]0;titulo\x07feito\nlinha falsa\x1b[2J")
        bruto = (e.pasta / "eventos.jsonl").read_text(encoding="utf-8")
        self.assertEqual(len(bruto.splitlines()), 1)
        self.assertNotIn("\\u001b", bruto)
        self.assertEqual(self._linhas(e)[0]["resumo"], "feitolinha falsa")

    def test_texto_longo_e_cortado(self):
        e = self.abrir()
        e.evento(1.0, "entrega", resumo="a" * 5000)
        self.assertLess(len(self._linhas(e)[0]["resumo"]), 300)

    def test_evento_com_valor_que_nao_e_json_falha(self):
        with self.assertRaises(TypeError):
            self.abrir().evento(1.0, "x", valor=object())


if __name__ == "__main__":
    unittest.main()
