"""Testes da fumaça (briefing 2d-5a, seção 1.7): `python3 -m roteador.fumaca`.
Tests for the smoke run (briefing 2d-5a, section 1.7): `python3 -m roteador.fumaca`.

Com um adaptador falso que cria os arquivos que um agente de verdade criaria. O relógio é o falso,
então nenhum caso dorme.
With a fake adapter that creates the files a real agent would create. The clock is the fake one,
so no case sleeps.
"""
import contextlib
import io
import os
import re
import shlex
import tempfile
import unittest
from pathlib import Path

from roteador import caixa, fumaca
from roteador.tests.apoio import (
    MOTIVO_SEM_ALARME, MOTIVO_SEM_FIFO, PODE_CRIAR_LINK, TEM_ALARME, TEM_FIFO, com_prazo,
)
from roteador.tests.falsos import RelogioFalso

CAMINHO = re.compile(r"(\.orquestra/fumaca/\S+\.txt)")
PADRAO = ("orquestrador", "backend", "docstrings")
CLIS = {"orquestrador": "claude", "backend": "codex", "docstrings": "agy"}


class AdaptadorDeFumaca:
    """Um agente falso: cria `<chave>-<id>-1.txt` ao abrir e `-2.txt` ao receber a segunda linha.
    A fake agent: creates `<key>-<id>-1.txt` on opening and `-2.txt` on receiving the second line."""

    def __init__(self, omitir=(), conteudo=None, nao_pronto=(), nao_fecha=(), fifo=(), recusa_digitar=()):
        self.omitir, self.conteudo, self.fifo = set(omitir), conteudo or {}, set(fifo)
        self.nao_pronto, self.nao_fecha = set(nao_pronto), set(nao_fecha)
        self.recusa_digitar = set(recusa_digitar)
        self.operacoes, self.janelas = [], {}

    def chave(self, ident):
        return self.janelas[ident]["titulo"].removeprefix("fumaca-")

    def abrir(self, titulo, pasta, linha):
        ident = f"f{len(self.janelas) + 1}"
        self.janelas[ident] = {"pasta": Path(pasta), "titulo": titulo, "viva": True}
        self.operacoes.append(("abrir", self.chave(ident)))
        self._agir(ident, shlex.split(linha)[-1], 1)
        return ident

    def pronto(self, ident, timeout_s):
        self.operacoes.append(("pronto", self.chave(ident)))
        return self.chave(ident) not in self.nao_pronto

    def digitar(self, ident, linha):
        if self.chave(ident) in self.recusa_digitar:
            self.operacoes.append(("recusou", self.chave(ident)))
            return False
        self.operacoes.append(("digitar", self.chave(ident)))
        self._agir(ident, linha, 2)
        return True

    def vivo(self, ident):
        return self.janelas[ident]["viva"]

    def fechar(self, ident):
        self.operacoes.append(("fechar", self.chave(ident)))
        if self.chave(ident) not in self.nao_fecha:
            self.janelas[ident]["viva"] = False

    def _agir(self, ident, texto, numero):
        chave = self.chave(ident)
        if (chave, numero) in self.omitir:
            return
        alvo = self.janelas[ident]["pasta"] / CAMINHO.search(texto).group(1)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        if (chave, numero) in self.fifo:
            os.mkfifo(alvo)
            return
        alvo.write_text(self.conteudo.get((chave, numero), "OK" if numero == 1 else "OK2") + "\n",
                        encoding="utf-8")


class BaseDaFumaca(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.pasta = self.base / "orquestra-teste"
        self.pasta.mkdir()
        self.relogio = RelogioFalso()
        self.adaptador = AdaptadorDeFumaca()
        self.resolvidos, self.conferencias, self.criacoes = [], [], []
        self.recusa_do_perfil = None
        self.ambiente = {}

    def conferir(self, ai_jail, pasta, cli):
        self.conferencias.append((ai_jail, Path(pasta), cli))
        if self.recusa_do_perfil:
            raise self.recusa_do_perfil

    def resolver(self, nome, home, proibidas=()):
        self.resolvidos.append((nome, Path(home), tuple(proibidas)))
        return Path(f"/opt/fake/{nome}")

    def criar_adaptador(self, plataforma, programa, estado, relogio, sessao):
        self.criacoes.append((plataforma, programa, estado, relogio, sessao))
        return self.adaptador

    def roda(self, *args, resolver=None):
        deps = fumaca.Dependencias(
            resolver=resolver or self.resolver, conferir_perfil=self.conferir,
            criar_adaptador=self.criar_adaptador, relogio=self.relogio, home=self.home,
            ambiente=self.ambiente,
        )
        saida, erro = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(erro):
            codigo = fumaca.main(list(args), deps)
        return codigo, saida.getvalue(), erro.getvalue()

    def padrao(self, *extra, pasta=None):
        return self.roda("--plataforma", "tmux", "--pasta", str(pasta or self.pasta),
                         "--timeout", "5", *extra)

    def linha_da_tabela(self, saida, chave):
        (linha,) = [x for x in saida.splitlines() if x.startswith(chave)]
        return linha.split()[1:]


class Fumaca(BaseDaFumaca):
    # -- tudo certo / all well --

    def test_tudo_certo_sai_0_com_a_tabela_toda_ok(self):
        codigo, saida, erro = self.padrao()
        self.assertEqual((codigo, erro), (0, ""))
        for chave in PADRAO:
            self.assertEqual(self.linha_da_tabela(saida, chave), ["ok"] * 6)
        for coluna in ("abriu", "entrega 1", "pronto", "digitou", "entrega 2", "fechou"):
            self.assertIn(coluna, saida)

    def test_cada_agente_passa_pelas_etapas_na_ordem_e_a_janela_fecha(self):
        self.padrao()
        for chave in PADRAO:
            self.assertEqual([op[0] for op in self.adaptador.operacoes if op[1] == chave],
                             ["abrir", "pronto", "digitar", "fechar"])
        self.assertFalse(any(j["viva"] for j in self.adaptador.janelas.values()))

    def test_o_padrao_e_um_agente_de_cada_cli_sem_o_opus(self):
        self.padrao()
        self.assertEqual({c[2] for c in self.conferencias}, {"claude", "codex", "agy"})
        self.assertEqual([c[2] for c in self.conferencias], [CLIS[k] for k in PADRAO])

    def test_agentes_escolhidos_na_linha_de_comando(self):
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 0)
        self.assertEqual([op[1] for op in self.adaptador.operacoes if op[0] == "abrir"], ["backend"])
        self.assertNotIn("orquestrador", saida)

    def test_o_perfil_e_conferido_na_pasta_com_o_ai_jail_resolvido_antes_de_cada_abertura(self):
        self.padrao()
        for ai_jail, pasta, _ in self.conferencias:
            self.assertEqual((ai_jail, pasta), (Path("/opt/fake/ai-jail"), self.pasta))

    def test_resolve_ai_jail_e_tmux_proibindo_a_pasta(self):
        self.padrao()
        self.assertEqual({r[0] for r in self.resolvidos}, {"ai-jail", "tmux"})
        for _, home, proibidas in self.resolvidos:
            self.assertEqual(home, self.home)
            self.assertIn(self.pasta, proibidas)

    def test_cria_o_adaptador_com_a_sessao_repo_fumaca_e_um_estado_fora_da_pasta(self):
        self.padrao()
        (plataforma, programa, estado, relogio, sessao), = self.criacoes
        self.assertEqual((plataforma, programa, sessao),
                         ("tmux", Path("/opt/fake/tmux"), "orquestra-teste-fumaca"))
        self.assertIs(relogio, self.relogio)
        self.assertEqual(estado.pasta, self.home / ".local" / "state" / "fuzkrigo-roteador"
                         / "orquestra-teste" / "fumaca")
        self.assertTrue(estado.pasta.is_dir())

    def test_o_adaptador_recebe_a_pasta_e_o_titulo_fumaca_chave(self):
        self.padrao()
        self.assertEqual({j["titulo"] for j in self.adaptador.janelas.values()},
                         {f"fumaca-{k}" for k in PADRAO})
        self.assertEqual({j["pasta"] for j in self.adaptador.janelas.values()}, {self.pasta})

    def test_os_arquivos_de_entrega_ficam_em_orquestra_fumaca(self):
        self.padrao()
        nomes = sorted(p.name for p in (self.pasta / ".orquestra" / "fumaca").iterdir())
        self.assertEqual(len(nomes), 6)
        for chave in PADRAO:
            self.assertEqual(len([n for n in nomes if n.startswith(f"{chave}-")]), 2)

    def test_uma_segunda_rodada_nao_aceita_os_arquivos_da_primeira(self):
        """Os arquivos ficam no `orquestra-teste`: o nome leva um id da execução.
        The files stay in `orquestra-teste`: the name carries a run id."""
        self.padrao()
        primeira = sorted((self.pasta / ".orquestra" / "fumaca").iterdir())
        self.adaptador = AdaptadorDeFumaca(omitir={("backend", 1)})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend")[1], "FALHOU")
        self.assertTrue(set(primeira) <= set((self.pasta / ".orquestra" / "fumaca").iterdir()))

    # -- falhas / failures --

    def test_entrega_2_que_nao_chega_no_tempo_sai_1_e_so_aquele_agente_falha(self):
        self.adaptador = AdaptadorDeFumaca(omitir={("backend", 2)})
        codigo, saida, _ = self.padrao()
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend"),
                         ["ok", "ok", "ok", "ok", "FALHOU", "ok"])
        self.assertEqual(self.linha_da_tabela(saida, "orquestrador"), ["ok"] * 6)
        self.assertEqual(self.linha_da_tabela(saida, "docstrings"), ["ok"] * 6)

    def test_o_tempo_de_espera_e_o_timeout_pelo_relogio(self):
        self.adaptador = AdaptadorDeFumaca(omitir={("backend", 1)})
        inicio = self.relogio.agora()
        self.padrao("--agentes", "backend")
        self.assertGreaterEqual(self.relogio.agora() - inicio, 5)
        self.assertLess(self.relogio.agora() - inicio, 20)

    def test_entrega_1_que_nao_chega_pula_as_etapas_seguintes_mas_fecha_a_janela(self):
        self.adaptador = AdaptadorDeFumaca(omitir={("orquestrador", 1)})
        codigo, saida, _ = self.padrao()
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "orquestrador"),
                         ["ok", "FALHOU", "-", "-", "-", "ok"])
        self.assertEqual([op[0] for op in self.adaptador.operacoes if op[1] == "orquestrador"],
                         ["abrir", "fechar"])

    def test_conteudo_diferente_de_ok_nao_conta(self):
        self.adaptador = AdaptadorDeFumaca(conteudo={("backend", 1): "NAO"})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend")[1], "FALHOU")

    def test_o_conteudo_da_entrega_2_precisa_ser_ok2(self):
        self.adaptador = AdaptadorDeFumaca(conteudo={("backend", 2): "OK"})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual((codigo, self.linha_da_tabela(saida, "backend")[4]), (1, "FALHOU"))

    def test_janela_que_nao_fica_pronta_nao_digita(self):
        self.adaptador = AdaptadorDeFumaca(nao_pronto={"backend"})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend"), ["ok", "ok", "FALHOU", "-", "-", "ok"])
        self.assertNotIn(("digitar", "backend"), self.adaptador.operacoes)

    def test_digitacao_recusada_pelo_adaptador_reprova_e_pula_a_entrega_2(self):
        """O `digitar` do Orca devolve False com um menu na tela (2d-5b) / Orca's `digitar` returns False."""
        self.adaptador = AdaptadorDeFumaca(recusa_digitar={"backend"})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend"), ["ok", "ok", "ok", "FALHOU", "-", "ok"])

    def test_janela_que_continua_viva_depois_de_fechar_reprova(self):
        self.adaptador = AdaptadorDeFumaca(nao_fecha={"backend"})
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual((codigo, self.linha_da_tabela(saida, "backend")[5]), (1, "FALHOU"))

    @unittest.skipUnless(PODE_CRIAR_LINK, "link simbólico / symlink")
    def test_pasta_orquestra_que_e_link_nao_e_lida(self):
        fora = self.base / "fora"
        fora.mkdir()
        (self.pasta / ".orquestra").symlink_to(fora)
        codigo, saida, _ = self.padrao("--agentes", "backend")
        self.assertEqual(codigo, 1)
        self.assertEqual(self.linha_da_tabela(saida, "backend")[1], "FALHOU")

    @unittest.skipUnless(TEM_FIFO, MOTIVO_SEM_FIFO)
    @unittest.skipUnless(TEM_ALARME, MOTIVO_SEM_ALARME)
    def test_entrega_que_e_fifo_vira_falhou_na_etapa_sem_travar(self):
        for numero, coluna in ((1, 1), (2, 4)):
            with self.subTest(entrega=numero):
                self.adaptador = AdaptadorDeFumaca(fifo={("backend", numero)})
                with com_prazo(10):
                    codigo, saida, _ = self.padrao("--agentes", "backend")
                self.assertEqual((codigo, self.linha_da_tabela(saida, "backend")[coluna]), (1, "FALHOU"))
                self.assertEqual(self.linha_da_tabela(saida, "backend")[5], "ok")
                self.setUp()

    def test_perfil_recusado_sai_1_com_a_instrucao_e_nao_abre_nada(self):
        self.recusa_do_perfil = caixa.PerfilDaCaixa("sem perfil; rode: ai-jail configure claude")
        codigo, saida, erro = self.padrao()
        self.assertEqual(codigo, 1)
        self.assertIn("ai-jail configure", erro)
        self.assertEqual([op for op in self.adaptador.operacoes if op[0] == "abrir"], [])

    def test_executavel_recusado_sai_1_com_a_mensagem(self):
        def recusa(nome, home, proibidas=()):
            from roteador.executaveis import ExecutavelRecusado
            raise ExecutavelRecusado(f"executável '{nome}' recusado: teste")
        codigo, _, erro = self.roda("--plataforma", "tmux", "--pasta", str(self.pasta), resolver=recusa)
        self.assertEqual(codigo, 1)
        self.assertIn("recusado", erro)
        self.assertEqual(self.criacoes, [])

    def test_pasta_com_nome_fora_do_padrao_sai_1(self):
        pasta = self.base / "nome com espaco"
        pasta.mkdir()
        codigo, _, erro = self.padrao(pasta=pasta)
        self.assertEqual(codigo, 1)
        self.assertIn("repo", erro)

    # -- argumentos / arguments --

    def test_argumentos_invalidos_saem_com_2(self):
        casos = {
            "plataforma desconhecida": ["--plataforma", "screen", "--pasta", str(self.pasta)],
            "sem plataforma": ["--pasta", str(self.pasta)],
            "sem pasta": ["--plataforma", "tmux"],
            "pasta que não existe": ["--plataforma", "tmux", "--pasta", str(self.base / "nao-existe")],
            "pasta relativa": ["--plataforma", "tmux", "--pasta", "relativa"],
            "agente desconhecido": ["--plataforma", "tmux", "--pasta", str(self.pasta), "--agentes", "x"],
            "agente repetido": ["--plataforma", "tmux", "--pasta", str(self.pasta),
                                "--agentes", "backend,backend"],
            "timeout zero": ["--plataforma", "tmux", "--pasta", str(self.pasta), "--timeout", "0"],
            "timeout não numérico": ["--plataforma", "tmux", "--pasta", str(self.pasta), "--timeout", "x"],
        }
        for nome, args in casos.items():
            with self.subTest(nome):
                self.criacoes.clear()
                codigo, saida, erro = self.roda(*args)
                self.assertEqual(codigo, 2, erro)
                self.assertEqual(saida, "")
                self.assertTrue(erro.strip())
                self.assertEqual(self.criacoes, [])



class FumacaNoOrca(BaseDaFumaca):
    """`--plataforma orca` (2d-5b): o `orca` vem do `ORCA_CLI_COMMAND` ou do wrapper em
    `~/.orca/cli/bin/orca`, nunca do PATH (o wrapper não está no PATH de um terminal comum).
    `--plataforma orca`: `orca` comes from `ORCA_CLI_COMMAND` or the wrapper in
    `~/.orca/cli/bin/orca`, never from PATH (the wrapper is not on a plain terminal's PATH)."""

    def setUp(self):
        super().setUp()
        self.wrapper = self.home / ".orca" / "cli" / "bin" / "orca"
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text("#!/bin/sh\n", encoding="utf-8")

    def orca(self, *extra):
        return self.roda("--plataforma", "orca", "--pasta", str(self.pasta), "--timeout", "5", *extra)

    def test_o_orca_e_resolvido_pelo_wrapper_e_nunca_pelo_nome(self):  # mutação 34
        codigo, _, erro = self.orca()
        self.assertEqual(codigo, 0, erro)
        self.assertEqual([r[0] for r in self.resolvidos], ["ai-jail", str(self.wrapper)])
        for _, home, proibidas in self.resolvidos:
            self.assertEqual(home, self.home)
            self.assertIn(self.pasta, proibidas)

    def test_orca_cli_command_vem_antes_do_wrapper(self):
        outro = self.base / "outra" / "orca"
        self.ambiente = {"ORCA_CLI_COMMAND": str(outro)}
        self.orca()
        self.assertEqual(self.resolvidos[1][0], str(outro))

    def test_orca_cli_command_relativo_e_recusado(self):
        self.ambiente = {"ORCA_CLI_COMMAND": "orca"}
        codigo, _, erro = self.orca()
        self.assertEqual(codigo, 1)
        self.assertIn("ORCA_CLI_COMMAND", erro)
        self.assertEqual(self.criacoes, [])

    def test_sem_orca_a_fumaca_para_e_manda_rodar_numa_aba_de_shell_do_orca(self):
        self.wrapper.unlink()
        codigo, saida, erro = self.orca()
        self.assertEqual(codigo, 1)
        self.assertIn("aba de shell do Orca", erro)
        self.assertEqual(self.criacoes, [])
        self.assertNotIn("orca", " ".join(r[0] for r in self.resolvidos))

    def test_cria_o_adaptador_orca_com_o_programa_resolvido(self):
        self.orca()
        (plataforma, programa, _, _, sessao), = self.criacoes
        self.assertEqual((plataforma, programa, sessao),
                         ("orca", Path(f"/opt/fake/{self.wrapper}"), "orquestra-teste-fumaca"))

    def test_a_fabrica_real_cria_o_adaptador_orca(self):
        from roteador.adaptadores.orca import AdaptadorOrca
        adaptador = fumaca._criar_adaptador("orca", Path("/x/orca"), None, self.relogio, "s-fumaca")
        self.assertIsInstance(adaptador, AdaptadorOrca)

    def test_as_dependencias_reais_leem_o_ambiente_do_processo(self):
        self.assertIs(fumaca.dependencias_reais().ambiente, os.environ)


if __name__ == "__main__":
    unittest.main()
