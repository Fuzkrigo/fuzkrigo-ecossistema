"""Testes do adaptador Orca, parte 1: a chamada da CLI, a saída dela e a pasta da issue (briefing 2d-5b,
seções 1.8, "Regras do adaptador Orca" e "Sonda complementar"). Os terminais estão em `test_orca_terminal.py`.
Tests for the Orca adapter, part 1: the CLI call, its output and the issue folder (briefing 2d-5b).
The terminals are in `test_orca_terminal.py`.

Com a CLI falsa de `apoio_orca.py` (um `executar` em memória): nenhum caso usa o Orca de verdade,
nem depende de POSIX. Uma classe roda a CLI falsa como processo (`[sys.executable, script]`), para
provar o caminho do `subprocess.run` com código de saída 1.
With the fake CLI from `apoio_orca.py` (an in-memory `executar`): no case uses the real Orca, nor
depends on POSIX. One class runs the fake CLI as a process, to prove the `subprocess.run` path with
exit code 1.
"""
import os
import subprocess
import unittest

from roteador.adaptadores import AdaptadorErro
from roteador.tests.apoio import PODE_CRIAR_LINK
from roteador.tests.apoio_orca import ORCA, BaseOrca as Base, envelope, erro_da_cli, linha_do_ps

QUATRO_MIB = 4 * 1024 * 1024
LIMITE_DO_PS = 10_000
# chmod de pasta só barra o `lstat` no POSIX e fora do root / folder chmod only blocks `lstat` on POSIX and outside root
SEM_PERMISSAO_DE_PASTA = not hasattr(os, "geteuid") or os.geteuid() == 0
MOTIVO_SEM_PERMISSAO = (
    "precisa de POSIX e de usuário que não seja root / needs POSIX and a non-root user"
)


class ChamadaDaCli(Base):
    """Regra 1: lista de argumentos, `--json`, stdin fechado, prazo; a saída é entrada não confiável.
    Rule 1: argument list, `--json`, closed stdin, timeout; the output is untrusted input."""

    def todas_as_operacoes(self):
        ident = self.abrir()
        self.adaptador.pronto(ident, 5)
        self.adaptador.digitar(ident, "Leia a instrução e siga.")
        self.adaptador.vivo(ident)
        self.adaptador.causa_da_saida(ident)
        self.adaptador.fechar(ident)

    def test_toda_chamada_e_lista_com_json_stdin_fechado_e_prazo(self):  # mutação 32
        self.todas_as_operacoes()
        self.assertEqual(set(self.nomes()), {
            "worktree ps", "repo add", "terminal create", "terminal wait", "terminal send",
            "terminal show", "terminal close",
        })
        for argv, opcoes in self.cli.chamadas:
            with self.subTest(argv=argv[1:3]):
                self.assertIsInstance(argv, list)
                self.assertEqual(argv[0], str(ORCA))
                self.assertEqual(argv[-1], "--json")
                self.assertIs(opcoes["stdin"], subprocess.DEVNULL)
                self.assertIs(opcoes["capture_output"], True)
                self.assertIs(opcoes["text"], True)
                self.assertEqual(opcoes["encoding"], "utf-8")
                self.assertIs(opcoes["check"], False)
                self.assertNotIn("shell", opcoes)
                self.assertIsInstance(opcoes["timeout"], (int, float))
                self.assertGreater(opcoes["timeout"], 0)

    def test_o_prazo_do_wait_e_o_timeout_ms_mais_uma_folga(self):
        ident = self.abrir()
        self.adaptador.pronto(ident, 12)
        argv, opcoes = self.cli.chamadas[-1]
        self.assertEqual(argv[argv.index("--timeout-ms") + 1], "12000")
        self.assertGreater(opcoes["timeout"], 12)

    def test_o_prazo_do_processo_acompanha_o_do_wait_acima_de_30_s(self):  # mutação 40
        """Um prazo de espera maior que o do comando comum (30 s) não pode ser cortado pelo processo.
        A wait timeout above the plain command timeout (30 s) must not be cut short by the process."""
        ident = self.abrir()
        self.adaptador.pronto(ident, 120)
        argv, opcoes = self.cli.chamadas[-1]
        self.assertEqual(argv[argv.index("--timeout-ms") + 1], "120000")
        self.assertGreater(opcoes["timeout"], 120)

    def test_prazo_zero_nao_vira_timeout_ms_zero(self):
        ident = self.abrir()
        self.adaptador.pronto(ident, 0)
        argv, _ = self.cli.chamadas[-1]
        self.assertEqual(argv[argv.index("--timeout-ms") + 1], "1")

    def test_cli_que_nao_executa_passa_do_prazo_ou_nao_decodifica_vira_adaptadorerro(self):
        falhas = (
            FileNotFoundError(2, "No such file or directory"),
            subprocess.TimeoutExpired([str(ORCA)], 30),
            UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
        )
        for falha in falhas:
            with self.subTest(falha=type(falha).__name__):
                self.responder("terminal show", falha)
                with self.assertRaises(AdaptadorErro):
                    self.adaptador.vivo("orca:term_1")

    def test_saida_acima_de_4_mib_e_recusada_mesmo_sendo_json_valido(self):
        grande = envelope({"terminal": {"connected": True, "preview": "a" * QUATRO_MIB}})
        self.responder("terminal show", (0, grande, ""))
        with self.assertRaises(AdaptadorErro) as contexto:
            self.adaptador.vivo("orca:term_1")
        self.assertIn("4 MiB", str(contexto.exception))

    def test_chave_repetida_e_recusada(self):  # mutação 29
        repetida = '{"ok": true, "result": {"terminal": {"connected": false, "connected": true}}}'
        self.responder("terminal show", (0, repetida, ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.vivo("orca:term_1")

    def test_nan_e_infinity_sao_recusados(self):
        for constante in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constante=constante):
                texto = '{"ok": true, "result": {"terminal": {"connected": true, "x": %s}}}' % constante
                self.responder("terminal show", (0, texto, ""))
                with self.assertRaises(AdaptadorErro):
                    self.adaptador.vivo("orca:term_1")

    def test_saida_que_nao_e_json_cita_o_codigo_e_o_stderr_limpo(self):
        self.responder("terminal show", (2, "não é json", "falhou \x1b[31mvermelho\x1b[0m"))
        with self.assertRaises(AdaptadorErro) as contexto:
            self.adaptador.vivo("orca:term_1")
        mensagem = str(contexto.exception)
        self.assertIn("2", mensagem)
        self.assertIn("falhou", mensagem)
        self.assertNotIn("\x1b", mensagem)
        self.assertNotIn("não é json", mensagem)

    def test_json_sem_ok_topo_que_nao_e_objeto_ou_aninhamento_fundo_sao_erro(self):
        for saida in ('{"result": {}}', "[1, 2]", '"ok"', "[" * 100000 + "]" * 100000,
                      '{"ok": "true", "result": {}}', '{"ok": null}'):
            with self.subTest(saida=saida[:20]):
                self.responder("terminal show", (0, saida, ""))
                with self.assertRaises(AdaptadorErro):
                    self.adaptador.vivo("orca:term_1")

    def test_ok_true_com_codigo_diferente_de_zero_e_erro(self):
        self.responder("terminal show", (1, envelope({"terminal": {"connected": True}}), ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.vivo("orca:term_1")

    def test_result_que_nao_e_objeto_e_erro(self):
        self.responder("terminal show", (0, {"ok": True, "result": [1]}, ""))
        with self.assertRaises(AdaptadorErro):
            self.adaptador.vivo("orca:term_1")


class NenhumTextoDeTela(Base):
    """Regra 2: a mensagem do `AdaptadorErro` cita o comando e o campo, nunca o stdout.
    Rule 2: the `AdaptadorErro` message names the command and the field, never the stdout."""

    def test_campo_faltando_no_show_cita_o_campo_e_nao_a_tela(self):  # mutação 31
        resposta = envelope({"terminal": {"handle": "term_1", "preview": "SEGREDO-DA-TELA",
                                          "title": "SEGREDO-DO-TITULO"}})
        self.responder("terminal show", (0, resposta, ""))
        with self.assertRaises(AdaptadorErro) as contexto:
            self.adaptador.vivo("orca:term_1")
        mensagem = str(contexto.exception)
        self.assertIn("terminal show", mensagem)
        self.assertIn("connected", mensagem)
        self.assertNotIn("SEGREDO", mensagem)

    def test_erro_da_cli_leva_so_o_comando_e_o_codigo(self):
        resposta = erro_da_cli("outro_codigo", nextSteps=["SEGREDO-DOS-PASSOS"])
        resposta["error"]["message"] = "SEGREDO-DA-MENSAGEM"
        self.responder("terminal show", (1, resposta, ""))
        with self.assertRaises(AdaptadorErro) as contexto:
            self.adaptador.vivo("orca:term_1")
        mensagem = str(contexto.exception)
        self.assertIn("terminal show", mensagem)
        self.assertIn("outro_codigo", mensagem)
        self.assertNotIn("SEGREDO", mensagem)

    def test_stdout_sem_ok_com_stderr_vazio_nao_vaza_a_tela_na_mensagem(self):  # mutação 43
        """Sem stderr, a mensagem diz `stderr vazio`; o stdout (com a tela) nunca entra no lugar dele.
        With no stderr, the message says `stderr vazio`; the stdout (with the screen) never takes its place."""
        saidas = (
            {"result": {"terminal": {"handle": "term_1", "preview": "SEGREDO-DA-TELA"}}},
            "SEGREDO-DA-TELA, e isto não é JSON",
        )
        for saida in saidas:
            with self.subTest(saida=str(saida)[:30]):
                self.responder("terminal show", (0, saida, ""))
                with self.assertRaises(AdaptadorErro) as contexto:
                    self.adaptador.vivo("orca:term_1")
                mensagem = str(contexto.exception)
                self.assertIn("stderr vazio", mensagem)
                self.assertNotIn("SEGREDO", mensagem)

    def test_codigo_de_erro_fora_da_regra_vira_desconhecido(self):
        for codigo in ("a\x1b[2Jb", "x" * 65, 7, None, ""):
            with self.subTest(codigo=repr(codigo)[:20]):
                resposta = erro_da_cli("qualquer")
                resposta["error"]["code"] = codigo
                self.responder("terminal show", (1, resposta, ""))
                with self.assertRaises(AdaptadorErro) as contexto:
                    self.adaptador.vivo("orca:term_1")
                self.assertIn("desconhecido", str(contexto.exception))
                self.assertNotIn("\x1b", str(contexto.exception))

    def test_erro_sem_objeto_error_vira_desconhecido(self):
        for erro in (None, "texto", []):
            with self.subTest(erro=erro):
                self.responder("terminal show", (1, {"ok": False, "error": erro}, ""))
                with self.assertRaises(AdaptadorErro) as contexto:
                    self.adaptador.vivo("orca:term_1")
                self.assertIn("desconhecido", str(contexto.exception))


class PastaDaIssue(Base):
    """D2 e D4: a pasta é registrada como `folder` uma vez, achada pelo caminho exato, e o seletor
    é o `address.worktree` copiado. D2 and D4: the folder is registered as `folder` once, found
    by the exact path, and the selector is the copied `address.worktree`."""

    def test_pasta_nova_e_registrada_como_folder_e_procurada_de_novo(self):
        self.abrir()
        self.assertEqual(self.cli.comandos()[:3], [
            ["worktree", "ps", "--json"],
            ["repo", "add", "--path", str(self.pasta), "--kind", "folder", "--json"],
            ["worktree", "ps", "--json"],
        ])
        self.assertEqual(self.nomes()[3], "terminal create")

    def test_pasta_ja_registrada_nao_e_registrada_de_novo(self):
        self.abrir()
        self.abrir()
        self.assertEqual(self.nomes().count("repo add"), 1)

    def test_procura_pelo_caminho_exato_e_nao_por_prefixo(self):  # mutação 15
        for caminho in (f"{self.pasta}-velha", self.pasta / "sub", self.pasta.parent, f"{self.pasta}/"):
            self.cli.registrar(caminho)
        self.abrir()
        self.assertIn("repo add", self.nomes())
        argv = self.cli.comandos()[3]
        self.assertEqual(argv[argv.index("--worktree") + 1], f"id:repo-ficticio-5::{self.pasta}")

    def test_o_seletor_e_o_address_worktree_copiado(self):
        self.cli.registrar(self.pasta, repo_id="Repo_Estranho.1")
        self.abrir()
        argv = self.cli.comandos()[1]
        self.assertEqual(argv[argv.index("--worktree") + 1], f"id:Repo_Estranho.1::{self.pasta}")
        self.assertNotIn("repo add", self.nomes())

    def test_ps_truncado_repete_com_limit_totalcount(self):
        self.cli.pagina = 2
        for i in range(3):
            self.cli.registrar(self.base / f"outra-{i}")
        self.cli.registrar(self.pasta)
        self.abrir()
        self.assertEqual(self.cli.comandos()[:2], [
            ["worktree", "ps", "--json"], ["worktree", "ps", "--limit", "4", "--json"],
        ])
        self.assertNotIn("repo add", self.nomes())

    def test_ps_fora_do_formato_e_erro_sem_abrir(self):
        corpo = {"worktrees": [], "totalCount": 0, "truncated": False}
        casos = {
            "worktrees não é lista": {**corpo, "worktrees": {}},
            "totalCount booleano": {**corpo, "totalCount": True},
            "totalCount texto": {**corpo, "totalCount": "0"},
            "truncated texto": {**corpo, "truncated": "false"},
            "sem truncated": {"worktrees": [], "totalCount": 0},
            "linha que não é objeto": {**corpo, "worktrees": ["x"]},
            "ainda truncado depois do limit": {**corpo, "totalCount": 9, "truncated": True},
            "truncado com totalCount zero": {**corpo, "truncated": True},
        }
        for nome, resultado in casos.items():
            with self.subTest(nome):
                self.cli.chamadas.clear()
                self.responder("worktree ps", (0, envelope(resultado), ""))
                with self.assertRaises(AdaptadorErro):
                    self.abrir()
                self.assertNotIn("terminal create", self.nomes())

    def ps(self, total, truncado, linhas=()):
        """Uma resposta do `worktree ps` / A `worktree ps` answer."""
        corpo = {"worktrees": list(linhas), "totalCount": total, "truncated": truncado}
        return 0, envelope(corpo), ""

    def assertPsRecusadoSemSeguir(self, mensagem, chamadas_do_ps):
        """Erro do adaptador citando `mensagem`, `chamadas_do_ps` vezes o `ps`, sem `repo add` nem `terminal create`.
        Adapter error naming `mensagem`, `chamadas_do_ps` times the `ps`, with no `repo add` nor `terminal create`."""
        with self.assertRaises(AdaptadorErro) as contexto:
            self.abrir()
        self.assertIn(mensagem, str(contexto.exception))
        self.assertEqual(self.nomes().count("worktree ps"), chamadas_do_ps)
        self.assertNotIn("repo add", self.nomes())
        self.assertNotIn("terminal create", self.nomes())

    def test_totalcount_booleano_com_truncated_nao_vira_limit_true(self):  # mutação 36
        """`True` é `int` no Python: sem a conferência, a CLI receberia `--limit True`.
        `True` is an `int` in Python: without the check, the CLI would get `--limit True`."""
        self.responder("worktree ps", self.ps(True, True))
        self.assertPsRecusadoSemSeguir("totalCount", 1)
        self.assertFalse(any("--limit" in argv for argv in self.cli.comandos()))

    def test_ps_que_continua_truncado_depois_do_limit_e_erro(self):  # mutação 37
        self.responder("worktree ps", self.ps(2, True), self.ps(2, True))
        self.assertPsRecusadoSemSeguir("continua truncada", 2)

    def test_totalcount_fora_de_1_a_10000_com_truncated_e_erro_sem_o_segundo_ps(self):  # mutação 38
        for total in (0, LIMITE_DO_PS + 1):
            with self.subTest(total=total):
                self.cli.chamadas.clear()
                self.responder("worktree ps", self.ps(total, True))
                self.assertPsRecusadoSemSeguir("totalCount fora de 1 a", 1)

    def test_totalcount_nos_limites_1_e_10000_e_aceito(self):  # mutação 38 (bordas / edges)
        for total in (1, LIMITE_DO_PS):
            with self.subTest(total=total):
                self.cli.chamadas.clear()
                completo = self.ps(total, False, [linha_do_ps(self.pasta, "r")])
                self.responder("worktree ps", self.ps(total, True), completo)
                self.abrir()
                self.assertEqual(self.cli.comandos()[1], ["worktree", "ps", "--limit", str(total), "--json"])

    def test_linha_do_ps_que_nao_e_objeto_e_erro_e_nada_e_registrado(self):  # mutação 39
        """Linha sem `path` é ignorada, mas a que nem é objeto continua sendo erro (decisão de 07/12).
        A row without `path` is ignored, but one that is not even an object is still an error (Dec 7 decision)."""
        casos = {
            "texto": ["texto"], "lista": [[1]], "número": [7], "nulo": [None],
            "depois da linha certa": [linha_do_ps(self.pasta, "r"), "texto"],
        }
        for nome, linhas in casos.items():
            with self.subTest(nome):
                self.cli.chamadas.clear()
                self.responder("worktree ps", self.ps(len(linhas), False, linhas))
                self.assertPsRecusadoSemSeguir("linha que não é objeto", 1)

    def test_linha_sem_path_ou_com_path_que_nao_e_texto_e_ignorada(self):
        """O `ps` lista espaços de outros projetos e ambientes: uma linha alheia fora do formato
        não derruba a abertura (decisão de 07/12). The `ps` lists workspaces of other projects and
        environments: a foreign row out of format does not bring the opening down."""
        self.cli.linhas = [{"address": None}, {"path": None}, {"path": 7}, {"path": ["x"]}]
        self.cli.registrar(self.pasta, repo_id="r-certo")
        self.abrir()
        self.assertNotIn("repo add", self.nomes())
        argv = self.cli.comandos()[1]
        self.assertEqual(argv[argv.index("--worktree") + 1], f"id:r-certo::{self.pasta}")

    def test_duas_linhas_com_o_mesmo_caminho_e_erro(self):
        self.cli.registrar(self.pasta)
        self.cli.registrar(self.pasta)
        with self.assertRaises(AdaptadorErro):
            self.abrir()
        self.assertNotIn("terminal create", self.nomes())

    def test_address_nulo_ou_fora_da_regra_e_erro_sem_abrir(self):
        caminho = str(self.pasta)
        casos = {
            "nulo": None, "texto": "id:x", "sem worktree": {"environment": "local"},
            "worktree não texto": {"worktree": 7},
            "path em vez de id": {"worktree": f"path:{caminho}"},
            "outra pasta": {"worktree": f"id:x::{caminho}-outra"},
            "pasta mais funda": {"worktree": f"id:x::{caminho}/sub"},
            "sem os dois-pontos duplos": {"worktree": f"id:x:{caminho}"},
            "com controle": {"worktree": f"id:x\x1b[2J::{caminho}"},
            "começa com hífen": {"worktree": f"-id:x::{caminho}"},
        }
        for nome, endereco in casos.items():
            with self.subTest(nome):
                self.cli.linhas = [{**linha_do_ps(self.pasta, "r"), "address": endereco}]
                self.cli.chamadas.clear()
                with self.assertRaises(AdaptadorErro):
                    self.abrir()
                self.assertNotIn("terminal create", self.nomes())

    def test_repo_add_com_erro_ou_pasta_que_nao_aparece_depois_e_erro(self):
        self.responder("repo add", (1, erro_da_cli("repo_add_failed"), ""))
        with self.assertRaises(AdaptadorErro):
            self.abrir()
        self.responder("repo add", (0, envelope({"repo": {"id": "r", "path": str(self.pasta)}}), ""))
        with self.assertRaises(AdaptadorErro):
            self.abrir()
        self.assertNotIn("terminal create", self.nomes())


class OrcaYaml(Base):
    """D4: qualquer coisa chamada `orca.yaml` na pasta barra o `repo add` (o Orca a rodaria fora da caixa).
    D4: anything named `orca.yaml` in the folder blocks `repo add` (Orca would run it outside the jail)."""

    def assertRecusado(self):
        with self.assertRaises(AdaptadorErro) as contexto:
            self.abrir()
        self.assertIn("orca.yaml", str(contexto.exception))
        self.assertNotIn("repo add", self.nomes())
        self.assertNotIn("terminal create", self.nomes())

    def test_arquivo_orca_yaml_e_recusado_antes_do_repo_add(self):  # mutação 20
        (self.pasta / "orca.yaml").write_text("scripts:\n  setup: echo fora\n", encoding="utf-8")
        self.assertRecusado()

    def test_pasta_orca_yaml_e_recusada(self):
        (self.pasta / "orca.yaml").mkdir()
        self.assertRecusado()

    @unittest.skipUnless(PODE_CRIAR_LINK, "link simbólico / symlink")
    def test_link_quebrado_orca_yaml_e_recusado(self):
        (self.pasta / "orca.yaml").symlink_to(self.base / "nao-existe")
        self.assertRecusado()

    @unittest.skipUnless(PODE_CRIAR_LINK, "link simbólico / symlink")
    def test_link_valido_orca_yaml_e_recusado(self):
        alvo = self.base / "alvo.yaml"
        alvo.write_text("x: 1\n", encoding="utf-8")
        (self.pasta / "orca.yaml").symlink_to(alvo)
        self.assertRecusado()

    @unittest.skipIf(SEM_PERMISSAO_DE_PASTA, MOTIVO_SEM_PERMISSAO)
    def test_falha_do_lstat_que_nao_e_nao_existe_barra_o_registro(self):  # mutação 35
        """Pasta sem permissão de busca: o `lstat` falha com EACCES, não com "não existe". Falha fechado (D4).
        Folder without search permission: `lstat` fails with EACCES, not "does not exist". Fails closed (D4)."""
        self.pasta.chmod(0o600)
        try:
            self.assertRecusado()
        finally:
            self.pasta.chmod(0o700)

    def test_sem_orca_yaml_o_repo_add_roda(self):
        (self.pasta / "orca.yml").write_text("x: 1\n", encoding="utf-8")
        self.abrir()
        self.assertIn("repo add", self.nomes())


if __name__ == "__main__":
    unittest.main()
