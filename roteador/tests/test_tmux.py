"""Testes do adaptador tmux (briefing 2d-5a, seção 1.6).
Tests for the tmux adapter (briefing 2d-5a, section 1.6).

Duas partes: com um `executar` falso (roda em qualquer sistema e prova o argv de cada operação) e
com tmux de verdade, num socket de nome único e numa pasta de sockets temporária (nunca o servidor
de sempre do usuário).
Two parts: with a fake `executar` (runs anywhere and proves each operation's argv) and with real
tmux, on a uniquely named socket and a temporary socket folder (never the user's usual server).
"""
import os
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path

from roteador.adaptadores import AdaptadorErro, comando_da_janela
from roteador.adaptadores.tmux import AdaptadorTmux
from roteador.relogio import RelogioDoSistema
from roteador.tests.falsos import RelogioFalso

TMUX = Path("/usr/bin/tmux")
LINHA = "'/x/ai-jail' --no-save-config -- claude 'prompt'"
CONF_ESPERADA = [
    "source-file -q ~/.tmux.conf",
    "source-file -q ~/.config/tmux/tmux.conf",
    "set -g remain-on-exit on",
    "set -g allow-rename off",
    "set -g automatic-rename off",
    "set -g set-clipboard off",
    "set -g allow-passthrough off",
    "set -g allow-set-title off",
    "set -g history-limit 50000",
]


class RelogioRegistrador(RelogioFalso):
    def __init__(self, eventos):
        super().__init__()
        self.eventos = eventos

    def dormir(self, segundos):
        self.eventos.append(("dormir", segundos))
        super().dormir(segundos)


class TmuxFalso:
    """O `executar` falso: guarda cada chamada e responde por subcomando.
    The fake `executar`: stores each call and answers by subcommand."""

    def __init__(self, eventos, respostas=None):
        self.eventos = eventos
        self.respostas = respostas or {}
        self.chamadas = []

    def __call__(self, argv, **opcoes):
        self.chamadas.append((argv, opcoes))
        self.eventos.append(("tmux", argv[5:]))
        resposta = self.respostas.get(argv[5], (0, "", ""))
        if callable(resposta):
            resposta = resposta(argv)
        elif isinstance(resposta, list):
            resposta = resposta.pop(0) if len(resposta) > 1 else resposta[0]
        if isinstance(resposta, BaseException):
            raise resposta
        codigo, saida, erro = resposta
        return subprocess.CompletedProcess(argv, codigo, saida, erro)

    def subcomandos(self):
        return [argv[5:] for argv, _ in self.chamadas]


class ComExecutorFalso(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        self.pasta = self.base / "pasta com 'aspas'"
        self.pasta.mkdir()
        self.eventos = []
        self.relogio = RelogioRegistrador(self.eventos)

    def adaptador(self, respostas=None, **extra):
        self.tmux = TmuxFalso(self.eventos, respostas)
        return AdaptadorTmux(
            TMUX, "fuzkrigo-teste", self.base / "estado", self.relogio, "repo-42",
            executar=self.tmux, **extra,
        )

    @property
    def conf(self):
        return self.base / "estado" / "tmux.conf"

    # -- o tmux.conf / the tmux.conf --

    def test_o_conf_tem_as_linhas_de_1_6_na_ordem_e_a_pasta_de_estado_e_criada(self):
        self.adaptador()
        self.assertEqual(self.conf.read_text(encoding="utf-8").splitlines(), CONF_ESPERADA)

    def test_as_linhas_de_seguranca_vem_depois_dos_source_file(self):
        self.adaptador()
        linhas = self.conf.read_text(encoding="utf-8").splitlines()
        ultimo_source = max(i for i, linha in enumerate(linhas) if linha.startswith("source-file"))
        primeiro_set = min(i for i, linha in enumerate(linhas) if linha.startswith("set "))
        self.assertLess(ultimo_source, primeiro_set)

    def test_o_conf_desliga_clipboard_passthrough_e_titulo(self):
        self.adaptador()
        texto = self.conf.read_text(encoding="utf-8")
        for linha in ("set -g set-clipboard off", "set -g allow-passthrough off",
                      "set -g allow-set-title off", "set -g remain-on-exit on"):
            self.assertIn(linha, texto)

    # -- validação na construção / validation on construction --

    def test_sessao_e_socket_fora_da_regra_sao_recusados(self):
        for sessao in ("", "a b", "a;b", "a" * 65, "-a", "a\n", "a:b", "a.b"):
            with self.subTest(sessao=sessao):
                with self.assertRaises(AdaptadorErro):
                    AdaptadorTmux(TMUX, "sock", self.base, self.relogio, sessao, executar=TmuxFalso([]))
        with self.assertRaises(AdaptadorErro):
            AdaptadorTmux(TMUX, "so/ck", self.base, self.relogio, "ok", executar=TmuxFalso([]))

    # -- abrir / open --

    def test_sem_sessao_abre_com_new_session(self):
        adaptador = self.adaptador({"has-session": (1, "", "no server running"),
                                    "new-session": (0, "%7\n", "")})
        ident = adaptador.abrir("42-spec-analista", self.pasta, LINHA)
        self.assertEqual(ident, "tmux:%7")
        self.assertEqual(self.tmux.subcomandos(), [
            ["has-session", "-t", "=repo-42"],
            ["new-session", "-d", "-s", "repo-42", "-n", "42-spec-analista", "-c", str(self.pasta),
             "-x", "200", "-y", "50", "-P", "-F", "#{pane_id}", comando_da_janela(self.pasta, LINHA)],
        ])

    def test_com_sessao_abre_com_new_window(self):
        adaptador = self.adaptador({"new-window": (0, "%8\n", "")})
        self.assertEqual(adaptador.abrir("42-spec-analista", self.pasta, LINHA), "tmux:%8")
        self.assertEqual(self.tmux.subcomandos(), [
            ["has-session", "-t", "=repo-42"],
            ["new-window", "-d", "-t", "=repo-42:", "-n", "42-spec-analista", "-c", str(self.pasta),
             "-P", "-F", "#{pane_id}", comando_da_janela(self.pasta, LINHA)],
        ])

    def test_toda_chamada_leva_L_e_f_e_nunca_roda_por_shell(self):
        adaptador = self.adaptador({"new-window": (0, "%8\n", "")})
        ident = adaptador.abrir("t", self.pasta, LINHA)
        adaptador.pronto(ident, 0)
        adaptador.digitar(ident, "oi")
        adaptador.vivo(ident)
        adaptador.fechar(ident)
        self.assertGreater(len(self.tmux.chamadas), 6)
        for argv, opcoes in self.tmux.chamadas:
            self.assertIsInstance(argv, list)
            self.assertEqual(argv[:5], [str(TMUX), "-L", "fuzkrigo-teste", "-f", str(self.conf)])
            self.assertFalse(opcoes.get("shell"))
            self.assertEqual(opcoes["stdin"], subprocess.DEVNULL)
            self.assertTrue(opcoes["capture_output"])
            self.assertTrue(opcoes["text"])
            self.assertGreater(opcoes["timeout"], 0)

    def test_saida_do_new_session_fora_do_formato_e_erro(self):
        for saida in ("", "x\n", "%7 extra\n", "%\n", "7\n", "%7\n%8\n", "%7;ls\n", "%-1\n"):
            with self.subTest(saida=saida):
                adaptador = self.adaptador({"has-session": (1, "", ""), "new-session": (0, saida, "")})
                with self.assertRaises(AdaptadorErro):
                    adaptador.abrir("t", self.pasta, LINHA)

    def test_titulo_fora_da_regra_e_recusado_sem_chamar_o_tmux(self):
        adaptador = self.adaptador()
        for titulo in ("", "a b", "a;b", "a" * 65, "a\n", "-a", "a'b", "a$b"):
            with self.subTest(titulo=titulo):
                with self.assertRaises(AdaptadorErro):
                    adaptador.abrir(titulo, self.pasta, LINHA)
        self.assertEqual(self.tmux.chamadas, [])

    def test_pasta_ou_linha_invalida_e_recusada_sem_chamar_o_tmux(self):
        adaptador = self.adaptador()
        for pasta, linha in ((Path("relativa"), LINHA), (self.base / "nao-existe", LINHA),
                             (self.pasta, ""), (self.pasta, "a\nb")):
            with self.subTest(pasta=str(pasta), linha=linha):
                with self.assertRaises(AdaptadorErro):
                    adaptador.abrir("t", pasta, linha)
        self.assertEqual(self.tmux.chamadas, [])

    def test_erro_do_tmux_vira_adaptadorerro_com_a_saida_limpa(self):
        adaptador = self.adaptador({"has-session": (1, "", ""),
                                    "new-session": (1, "", "\x1b[31mfalhou feio\x1b[0m")})
        with self.assertRaises(AdaptadorErro) as erro:
            adaptador.abrir("t", self.pasta, LINHA)
        self.assertIn("falhou feio", str(erro.exception))
        self.assertNotIn("\x1b", str(erro.exception))

    def test_tmux_que_nao_executa_ou_passa_do_prazo_vira_adaptadorerro(self):
        for excecao in (FileNotFoundError("sem tmux"), subprocess.TimeoutExpired("tmux", 30)):
            with self.subTest(excecao=type(excecao).__name__):
                adaptador = self.adaptador({"has-session": excecao})
                with self.assertRaises(AdaptadorErro):
                    adaptador.abrir("t", self.pasta, LINHA)

    # -- identificador / identifier --

    def test_identificador_fora_do_formato_e_recusado_antes_de_chamar_o_tmux(self):
        adaptador = self.adaptador()
        for ident in ("", "%7", "tmux:7", "tmux:%", "orca:%7", "tmux:%7;ls", "tmux:%7 ", "tmux: %7",
                      "tmux:%7\n", "tmux:%a"):
            for operacao in (lambda i: adaptador.pronto(i, 0), lambda i: adaptador.digitar(i, "x"),
                             adaptador.vivo, adaptador.fechar):
                with self.subTest(ident=ident):
                    with self.assertRaises(AdaptadorErro):
                        operacao(ident)
        self.assertEqual(self.tmux.chamadas, [])

    # -- digitar / type --

    def test_digitar_manda_o_texto_literal_com_l_e_dois_hifens_e_depois_o_enter_separado(self):
        adaptador = self.adaptador()
        self.assertIs(adaptador.digitar("tmux:%7", "Enter C-c -x $(echo pwn)"), True)
        self.assertEqual(self.eventos, [
            ("tmux", ["send-keys", "-t", "%7", "-l", "--", "Enter C-c -x $(echo pwn)"]),
            ("dormir", 0.3),
            ("tmux", ["send-keys", "-t", "%7", "Enter"]),
        ])

    def test_linha_literal_chega_inteira_ao_argv(self):
        adaptador = self.adaptador()
        for linha in ("Enter", "C-c", "-x", "it's \"q\"", "$(echo pwn)", "ação", "a;b|c&d", "`id`", "a" * 500):
            with self.subTest(linha=linha[:20]):
                self.tmux.chamadas.clear()
                adaptador.digitar("tmux:%7", linha)
                self.assertEqual(self.tmux.chamadas[0][0][-1], linha)

    def test_linha_vazia_longa_ou_com_controle_e_recusada_sem_chamar_o_tmux(self):
        adaptador = self.adaptador()
        for linha in ("", "a" * 501, "a\nb", "a\x1b[0m", "a\tb", "a\x00b", "a b", 5, None):
            with self.subTest(linha=repr(linha)[:20]):
                with self.assertRaises(AdaptadorErro):
                    adaptador.digitar("tmux:%7", linha)
        self.assertEqual(self.tmux.chamadas, [])

    def test_erro_no_send_keys_vira_adaptadorerro(self):
        adaptador = self.adaptador({"send-keys": (1, "", "can't find pane: %7")})
        with self.assertRaises(AdaptadorErro):
            adaptador.digitar("tmux:%7", "x")

    # -- vivo / alive --

    def test_vivo_depende_do_pane_dead(self):
        casos = {(0, "0\n", ""): True, (0, "1\n", ""): False, (1, "", "can't find pane"): False,
                 (0, "", ""): False, (0, "2\n", ""): False}
        for resposta, esperado in casos.items():
            with self.subTest(resposta=resposta):
                adaptador = self.adaptador({"display-message": resposta})
                self.assertIs(adaptador.vivo("tmux:%7"), esperado)
                self.assertEqual(self.tmux.subcomandos(),
                                 [["display-message", "-p", "-t", "%7", "#{pane_dead}"]])

    def test_vivo_com_tmux_que_nao_executa_levanta_em_vez_de_dizer_morto(self):
        adaptador = self.adaptador({"display-message": FileNotFoundError("sem tmux")})
        with self.assertRaises(AdaptadorErro):
            adaptador.vivo("tmux:%7")

    def test_causa_da_saida_e_none_sem_chamar_o_tmux(self):
        """O tmux não diz por que o pane saiu (2d-5b) / tmux does not say why the pane exited."""
        adaptador = self.adaptador()
        self.assertIsNone(adaptador.causa_da_saida("tmux:%7"))
        self.assertEqual(self.tmux.chamadas, [])

    # -- fechar / close --

    def test_fechar_usa_kill_pane(self):
        self.adaptador().fechar("tmux:%7")
        self.assertEqual(self.tmux.subcomandos(), [["kill-pane", "-t", "%7"]])

    def test_pane_que_ja_nao_existe_nao_e_erro(self):
        for erro in ("can't find pane: %7", "no server running on /tmp/tmux-1/x",
                     "error connecting to /tmp/tmux-1/x (No such file or directory)",
                     "server exited unexpectedly"):
            with self.subTest(erro=erro):
                self.adaptador({"kill-pane": (1, "", erro)}).fechar("tmux:%7")

    def test_outro_erro_ao_fechar_e_adaptadorerro(self):
        with self.assertRaises(AdaptadorErro):
            self.adaptador({"kill-pane": (1, "", "algo inesperado")}).fechar("tmux:%7")

    # -- pronto / ready (só pelo relógio injetado, sem dormir de verdade) --

    def telas(self, *telas, morto="0\n"):
        """As respostas: `capture-pane` devolve as telas em ordem e repete a última.
        The answers: `capture-pane` returns the screens in order and repeats the last."""
        return {"capture-pane": [(0, tela, "") for tela in telas], "display-message": (0, morto, "")}

    def test_tela_parada_so_fica_pronta_depois_de_estavel_s(self):
        adaptador = self.adaptador(self.telas("agente pronto\n"))
        inicio = self.relogio.agora()
        self.assertTrue(adaptador.pronto("tmux:%7", 60))
        self.assertEqual(self.relogio.agora() - inicio, 2.0)
        self.assertEqual(sum(1 for s in self.tmux.subcomandos() if s[0] == "capture-pane"), 5)

    def test_estavel_s_e_intervalo_s_sao_configuraveis(self):
        adaptador = self.adaptador(self.telas("x\n"), estavel_s=1.0, intervalo_s=0.25)
        inicio = self.relogio.agora()
        self.assertTrue(adaptador.pronto("tmux:%7", 60))
        self.assertEqual(self.relogio.agora() - inicio, 1.0)

    def test_tela_que_muda_recomeca_a_contagem(self):
        adaptador = self.adaptador(self.telas("a\n", "b\n", "b\n"))
        inicio = self.relogio.agora()
        self.assertTrue(adaptador.pronto("tmux:%7", 60))
        self.assertEqual(self.relogio.agora() - inicio, 2.5)

    def test_tela_que_muda_sem_parar_estoura_o_prazo(self):
        contador = iter(range(1000))
        adaptador = self.adaptador({"capture-pane": lambda argv: (0, f"{next(contador)}\n", ""),
                                    "display-message": (0, "0\n", "")})
        self.assertFalse(adaptador.pronto("tmux:%7", 3))
        self.assertGreaterEqual(self.relogio.agora() - 1000.0, 3)

    def test_tela_vazia_nunca_e_pronta(self):
        for vazia in ("", "\n\n   \n"):
            with self.subTest(vazia=repr(vazia)):
                self.relogio.t = 1000.0
                adaptador = self.adaptador(self.telas(vazia))
                self.assertFalse(adaptador.pronto("tmux:%7", 5))

    def test_janela_morta_e_falso_na_hora_sem_dormir(self):
        adaptador = self.adaptador(self.telas("x\n", morto="1\n"))
        self.assertFalse(adaptador.pronto("tmux:%7", 60))
        self.assertEqual([e for e in self.eventos if e[0] == "dormir"], [])

    def test_capture_pane_com_erro_e_falso(self):
        adaptador = self.adaptador({"capture-pane": (1, "", "can't find pane"),
                                    "display-message": (0, "0\n", "")})
        self.assertFalse(adaptador.pronto("tmux:%7", 60))

    def test_prazo_zero_le_uma_vez_e_devolve_falso_se_nao_estabilizou(self):
        adaptador = self.adaptador(self.telas("x\n"))
        self.assertFalse(adaptador.pronto("tmux:%7", 0))
        self.assertEqual(sum(1 for s in self.tmux.subcomandos() if s[0] == "capture-pane"), 1)

    def test_a_captura_e_de_texto_puro_do_pane_certo(self):
        adaptador = self.adaptador(self.telas("x\n"))
        adaptador.pronto("tmux:%7", 0)
        self.assertIn(["capture-pane", "-p", "-t", "%7"], self.tmux.subcomandos())


# --- com tmux de verdade / with real tmux -------------------------------------------------

LEITOR = """\
echo pronto
pwd
while IFS= read -r linha; do printf '%s\\n' "$linha" >> "$1"; done
"""


@unittest.skipUnless(shutil.which("tmux") and os.name == "posix", "sem tmux no PATH / no tmux on PATH")
class ComTmuxDeVerdade(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.base = Path(temporaria.name).resolve()
        (self.base / "home").mkdir()
        (self.base / "sockets").mkdir(mode=0o700)
        self.env = {**os.environ, "HOME": str(self.base / "home"), "TMUX_TMPDIR": str(self.base / "sockets"),
                    "TERM": "xterm", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
        self.env.pop("TMUX", None)
        self.socket = f"fuzkrigo-teste-{uuid.uuid4().hex[:12]}"
        self.pasta = self.base / "pasta com 'aspas' e espaço"
        self.pasta.mkdir()
        self.saida = self.base / "saida.txt"
        self.leitor = self.base / "leitor.sh"
        self.leitor.write_text(LEITOR, encoding="utf-8")
        self.adaptador = AdaptadorTmux(
            Path(shutil.which("tmux")), self.socket, self.base / "estado", RelogioDoSistema(),
            "repo-42", executar=self.executar, estavel_s=0.4, intervalo_s=0.1,
        )
        self.addCleanup(lambda: self.tmux("kill-server"))

    def executar(self, argv, **opcoes):
        return subprocess.run(argv, env=self.env, **opcoes)

    def tmux(self, *args):
        processo = subprocess.run(
            [shutil.which("tmux"), "-L", self.socket, "-f", str(self.base / "estado" / "tmux.conf"), *args],
            env=self.env, capture_output=True, text=True, encoding="utf-8", check=False,
        )
        return processo.stdout.strip()

    def abrir_leitor(self, titulo="leitor"):
        linha = f"sh {shlex.quote(str(self.leitor))} {shlex.quote(str(self.saida))}"
        return self.adaptador.abrir(titulo, self.pasta, linha)

    def pane(self, ident):
        return ident.split(":", 1)[1]

    def esperar(self, condicao, segundos=8.0):
        limite = time.monotonic() + segundos
        while time.monotonic() < limite:
            if condicao():
                return True
            time.sleep(0.05)
        return False

    def linhas_recebidas(self):
        return self.saida.read_text(encoding="utf-8").splitlines() if self.saida.exists() else []

    def test_a_janela_abre_na_pasta_com_espaco_e_aspas_e_com_o_titulo_certo(self):
        ident = self.abrir_leitor("42-spec-analista")
        pane = self.pane(ident)
        self.assertRegex(ident, r"^tmux:%\d+$")
        self.assertTrue(self.esperar(lambda: self.tmux("display-message", "-p", "-t", pane,
                                                       "#{pane_current_path}") == str(self.pasta)))
        self.assertEqual(self.tmux("display-message", "-p", "-t", pane, "#{window_name}"), "42-spec-analista")

    def test_o_conf_vale_no_servidor(self):
        self.abrir_leitor()
        for opcao, valor in (("remain-on-exit", "on"), ("set-clipboard", "off"),
                             ("allow-passthrough", "off"), ("allow-rename", "off"),
                             ("automatic-rename", "off"), ("history-limit", "50000")):
            with self.subTest(opcao=opcao):
                self.assertEqual(self.tmux("show-options", "-gv", opcao), valor)

    def test_pronto_numa_tela_parada_e_falso_numa_que_muda_sem_parar(self):
        ident = self.abrir_leitor()
        self.assertTrue(self.adaptador.pronto(ident, 10))
        mudando = self.adaptador.abrir(
            "mudando", self.pasta, "sh -c 'while :; do date +%N; sleep 0.05; done'")
        self.assertFalse(self.adaptador.pronto(mudando, 1.5))

    def test_digitar_entrega_a_linha_exata(self):
        ident = self.abrir_leitor()
        self.assertTrue(self.adaptador.pronto(ident, 10))
        linhas = ["Enter C-c", "-x", "it's \"q\"", "$(echo pwn)", "ação", "a;b|c&d", "`id`", "C-m", "Escape"]
        for linha in linhas:
            self.adaptador.digitar(ident, linha)
        self.assertTrue(self.esperar(lambda: len(self.linhas_recebidas()) >= len(linhas)))
        self.assertEqual(self.linhas_recebidas(), linhas)

    def test_vivo_e_verdadeiro_rodando_e_falso_depois_que_o_processo_sai_com_a_tela_ainda_la(self):
        ident = self.adaptador.abrir("curto", self.pasta, "sh -c 'echo fim; exit 0'")
        self.assertTrue(self.esperar(lambda: not self.adaptador.vivo(ident)))
        self.assertIn(self.pane(ident), self.tmux("list-panes", "-a", "-F", "#{pane_id}").split())
        longo = self.abrir_leitor("longo")
        self.assertTrue(self.adaptador.vivo(longo))

    def test_fechar_duas_vezes_nao_levanta_e_a_janela_some(self):
        ident = self.abrir_leitor()
        self.adaptador.fechar(ident)
        self.adaptador.fechar(ident)
        self.assertFalse(self.adaptador.vivo(ident))

    def test_depois_de_fechar_tudo_o_servidor_acaba_e_abrir_de_novo_funciona(self):
        ident = self.abrir_leitor()
        self.adaptador.fechar(ident)
        self.assertTrue(self.adaptador.vivo(self.abrir_leitor("outra")))

    def test_a_segunda_janela_entra_na_mesma_sessao(self):
        self.abrir_leitor("primeira")
        self.abrir_leitor("segunda")
        self.assertEqual(self.tmux("list-windows", "-t", "=repo-42", "-F", "#{window_name}").split(),
                         ["primeira", "segunda"])

    def test_sequencia_de_escape_de_titulo_nao_muda_o_titulo_do_painel(self):
        ident = self.adaptador.abrir(
            "titulo", self.pasta, "sh -c \"printf '\\033]2;x\\033\\\\\\\\'; sleep 3\"")
        pane = self.pane(ident)
        time.sleep(1.0)
        self.assertNotEqual(self.tmux("display-message", "-p", "-t", pane, "#{pane_title}"), "x")

    def test_o_servidor_e_o_do_roteador_e_nao_o_de_sempre(self):
        self.abrir_leitor()
        sockets = list((self.base / "sockets").rglob(self.socket))
        self.assertEqual(len(sockets), 1)


if __name__ == "__main__":
    unittest.main()
