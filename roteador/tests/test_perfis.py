"""Testes da linha de comando de cada CLI (briefing 2d-2, seções 1.4 e 1.7).
Tests for each CLI's command line (briefing 2d-2, sections 1.4 and 1.7).

Cobre o argv de cada um dos 15 agentes nas três CLIs, a validação do contexto,
o TOML do Codex e o agent.md do Antigravity. A prova da linha de shell, com o
agentes.bash de verdade, está em test_shell.py.
Covers the argv of each of the 15 agents on the three CLIs, context validation,
the Codex TOML and the Antigravity agent.md. The shell-line proof, with the real
agentes.bash, is in test_shell.py.
"""
import dataclasses
import hashlib
import json
import tempfile
import tomllib
import unittest
import uuid
from pathlib import Path
from unittest import mock

from roteador import catalogo, escrita, papel, perfis
from roteador.tests.apoio import PODE_CRIAR_LINK, RAIZ

AGENTES = catalogo.carregar(RAIZ)
CLAUDE = [a for a in AGENTES.values() if a.cli == "claude"]
CODEX = [a for a in AGENTES.values() if a.cli == "codex"]
AGY = [a for a in AGENTES.values() if a.cli == "agy"]
GIT_NEGADOS = [
    "Bash(git push *)", "Bash(git commit *)", "Bash(git merge *)", "Bash(git rebase *)",
    "Bash(git reset *)", "Bash(git checkout *)", "Bash(git switch *)", "Bash(git branch *)",
]
SERVIDOR_LINEAR = {"serverUrl": "https://mcp.linear.app/*"}


def contexto_para(agente, pasta, **mudancas):
    """Contexto válido para o agente; a sessão só existe no Claude.
    Valid context for the agent; the session only exists on Claude."""
    campos = {
        "issue": "42", "no": "revisao", "tarefa": None, "rodada": 1,
        "id_sessao": str(uuid.uuid4()) if agente.cli == "claude" else None,
        "prompt_inicial": "Leia .orquestra/42/tarefa.md e responda OK.",
        "home": Path(pasta) / "home", "pasta_textos": Path(pasta) / "estado",
    }
    campos.update(mudancas)
    return perfis.Contexto(**campos)


def valor_de(argv, flag):
    """O argumento logo depois da flag, que tem de aparecer uma vez só.
    The argument right after the flag, which must appear exactly once."""
    assert argv.count(flag) == 1, f"{flag} deveria aparecer uma vez em {argv}"
    return argv[argv.index(flag) + 1]


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = pasta.name

    def contexto(self, agente, **mudancas):
        return contexto_para(agente, self.pasta, **mudancas)

    def argv(self, agente, **mudancas):
        return perfis.montar_argv(agente, self.contexto(agente, **mudancas))


class TodosOsAgentes(Base):
    def test_cada_um_dos_15_monta_o_argv_sem_erro(self):
        self.assertEqual(len(AGENTES), 15)
        for chave, agente in AGENTES.items():
            with self.subTest(chave=chave):
                argv = self.argv(agente)
                self.assertEqual(argv[0], agente.cli)
                self.assertTrue(all(isinstance(item, str) for item in argv))
                self.assertEqual(argv[-1], "Leia .orquestra/42/tarefa.md e responda OK.")

    def test_modelo_do_catalogo_em_todos(self):
        for agente in AGENTES.values():
            self.assertEqual(valor_de(self.argv(agente), "--model" if agente.cli != "codex" else "-m"),
                             agente.modelo, agente.chave)

    def test_o_texto_do_papel_nunca_entra_literal_no_argv(self):
        for agente in AGENTES.values():
            if agente.cli == "agy":
                continue
            texto = papel.texto_do_papel(agente, RAIZ)
            argv = self.argv(agente)
            self.assertFalse(any(texto[:80] in item for item in argv), agente.chave)
            self.assertEqual(sum(perfis.MARCADOR_PAPEL in item for item in argv), 1, agente.chave)


class PerfilDoClaude(Base):
    def configuracao(self, agente):
        return json.loads(valor_de(self.argv(agente), "--settings"))

    def test_flags_fixas_e_do_catalogo(self):
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                contexto = self.contexto(agente)
                argv = perfis.montar_argv(agente, contexto)
                self.assertEqual(valor_de(argv, "--setting-sources"), "project,local")
                self.assertEqual(valor_de(argv, "--effort"), agente.esforco)
                self.assertEqual(valor_de(argv, "--permission-mode"), "auto")
                self.assertEqual(valor_de(argv, "--session-id"), contexto.id_sessao)
                self.assertEqual(valor_de(argv, "--append-system-prompt"), perfis.MARCADOR_PAPEL)
                self.assertEqual(argv[-2], perfis.MARCADOR_PAPEL)

    def test_tools_e_exatamente_o_do_catalogo(self):
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                self.assertEqual(
                    valor_de(self.argv(agente), "--tools").split(","), list(agente.ferramentas),
                )

    def test_mcp_bloqueado_em_todos_menos_no_project_manager(self):
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                argv = self.argv(agente)
                if agente.chave == "project-manager":
                    self.assertNotIn("--disallowedTools", argv)
                else:
                    self.assertEqual(valor_de(argv, "--disallowedTools"), "mcp__*")

    def test_conectores_desligados_menos_no_project_manager(self):
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                config = self.configuracao(agente)
                if agente.chave == "project-manager":
                    self.assertEqual(config["allowedMcpServers"], [SERVIDOR_LINEAR])
                    self.assertNotIn("disableClaudeAiConnectors", config)
                else:
                    self.assertIs(config["disableClaudeAiConnectors"], True)
                    self.assertNotIn("allowedMcpServers", config)

    def test_claude_md_global_excluido_pela_home_do_contexto(self):
        for agente in CLAUDE:
            home = (Path(self.pasta) / "home").as_posix()
            self.assertEqual(
                self.configuracao(agente)["claudeMdExcludes"], [f"{home}/.claude/CLAUDE.md"],
            )

    def test_sugestao_de_prompt_desligada_em_todos(self):
        # O roteador digita nas janelas: a sugestão cinza não pode virar prompt enviado sem querer.
        # The router types into the windows: the grey suggestion must not become a prompt sent by accident.
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                self.assertIs(self.configuracao(agente)["promptSuggestionEnabled"], False)

    def test_regras_deny_de_git(self):
        for agente in CLAUDE:
            self.assertEqual(self.configuracao(agente)["permissions"]["deny"], GIT_NEGADOS)

    def test_so_o_hook_de_estilo_nos_papeis_que_escrevem(self):
        for agente in CLAUDE:
            with self.subTest(chave=agente.chave):
                self.assertTrue({"Write", "Edit"} & set(agente.ferramentas))
                hooks = self.configuracao(agente)["hooks"]
                self.assertEqual(list(hooks), ["PreToolUse"])
                (grupo,) = hooks["PreToolUse"]
                self.assertEqual(grupo["matcher"], "Write|Edit")
                (hook,) = grupo["hooks"]
                self.assertEqual(hook["type"], "command")
                self.assertIn("$HOME/.claude/hooks/check_style_prohibitions.py", hook["command"])
                self.assertNotIn("check_planning_docs", json.dumps(hooks))

    def test_agente_sem_escrita_nao_leva_hook(self):
        somente_leitura = dataclasses.replace(AGENTES["qa"], ferramentas=("Read", "Grep"))
        argv = perfis.montar_argv(somente_leitura, self.contexto(somente_leitura))
        self.assertNotIn("hooks", json.loads(valor_de(argv, "--settings")))

    def test_uuid_valido_obrigatorio_no_claude(self):
        agente = AGENTES["qa"]
        argv = self.argv(agente)
        self.assertEqual(str(uuid.UUID(valor_de(argv, "--session-id"))), valor_de(argv, "--session-id"))
        with self.assertRaises(perfis.PerfilInvalido):
            self.argv(agente, id_sessao=None)

    def test_sessao_so_vale_no_claude(self):
        for agente in CODEX + AGY:
            with self.subTest(chave=agente.chave):
                with self.assertRaises(perfis.PerfilInvalido):
                    self.argv(agente, id_sessao=str(uuid.uuid4()))


ESCAPES_TOML = [
    "simples",
    "aspas 'simples' e \"duplas\"",
    "barra \\ invertida \\\\ dupla e \\n literal",
    'triplas """ e \'\'\'',
    "quebra\nde linha\r\ne tabulação\t",
    "emoji \U0001F600 e acento ação",
    "".join(chr(c) for c in range(0x00, 0x20)),
    "".join(chr(c) for c in range(0x7F, 0xA0)),
    "separador   e  ",
    '\'"$(cat /etc/passwd)"\'',
    "",
]


class PerfilDoCodex(Base):
    def test_argumentos_fixos_e_do_catalogo(self):
        for agente in CODEX:
            with self.subTest(chave=agente.chave):
                argv = self.argv(agente)
                self.assertEqual(valor_de(argv, "-s"), "danger-full-access")
                self.assertEqual(valor_de(argv, "--ask-for-approval"), "never")
                self.assertEqual(valor_de(argv, "-m"), agente.modelo)
                self.assertIn(f"model_reasoning_effort={agente.esforco}", argv)
                self.assertEqual(argv[-2], "developer_instructions=" + perfis.MARCADOR_PAPEL)

    def test_busca_na_web_desligada_em_todos(self):
        for agente in CODEX:
            with self.subTest(chave=agente.chave):
                argv = self.argv(agente)
                self.assertIn('web_search="disabled"', argv)
                self.assertNotIn("--search", argv)

    def test_sem_as_chaves_descartadas_pelas_sondas(self):
        for agente in CODEX:
            junto = " ".join(self.argv(agente))
            self.assertNotIn("project_doc_max_bytes", junto)
            self.assertNotIn("model_instructions_file", junto)
            self.assertNotIn("mcp_servers", junto)

    def test_toml_ida_e_volta(self):
        for texto in ESCAPES_TOML:
            with self.subTest(texto=texto[:30]):
                literal = perfis.string_toml(texto)
                self.assertEqual(tomllib.loads("x = " + literal)["x"], texto)

    def test_toml_em_uma_linha_sem_controle_e_com_unicode_literal(self):
        literal = perfis.string_toml("a\nb\tc\x00d\x7fe\x85f \U0001F600 ação")
        self.assertTrue(literal.startswith('"') and literal.endswith('"'))
        self.assertFalse(any(ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0 for c in literal))
        self.assertIn("\U0001F600 ação", literal)

    def test_arquivo_do_codex_e_a_string_toml_e_o_do_claude_e_o_texto(self):
        self.assertEqual(perfis.texto_para_arquivo(AGENTES["backend"], 'a"b'), '"a\\"b"')
        self.assertEqual(perfis.texto_para_arquivo(AGENTES["qa"], 'a"b'), 'a"b')

    def test_gravar_texto_do_codex_e_do_claude(self):
        for chave, esperado in (("backend", '"x\\u000Ay"'), ("qa", "x\ny")):
            agente = AGENTES[chave]
            contexto = self.contexto(agente)
            textos = perfis.gravar_texto_do_papel(agente, contexto, "x\ny")
            self.assertEqual(list(textos), [perfis.MARCADOR_PAPEL])
            caminho = textos[perfis.MARCADOR_PAPEL]
            self.assertEqual(caminho.read_text(encoding="utf-8"), esperado)
            self.assertEqual(caminho.parent, contexto.pasta_textos)

    def test_gravar_cria_a_pasta_que_nao_existe(self):
        agente = AGENTES["backend"]
        fundo = Path(self.pasta) / "a" / "b" / "c"
        contexto = self.contexto(agente, pasta_textos=fundo)
        perfis.gravar_texto_do_papel(agente, contexto, "x")
        self.assertTrue(fundo.is_dir())

    def test_argumento_acima_de_128_kib_e_recusado(self):
        """Com \\n virando seis bytes, 100 mil bytes de texto estouram o limite do Linux.
        With \\n becoming six bytes, 100 thousand bytes of text exceed the Linux limit."""
        agente = AGENTES["backend"]
        with self.assertRaises(perfis.PerfilInvalido) as erro:
            perfis.gravar_texto_do_papel(agente, self.contexto(agente), "\n" * 25_000)
        self.assertIn("131072", str(erro.exception))


class PerfilDoAntigravity(Base):
    def test_argv_exato(self):
        for agente in AGY:
            with self.subTest(chave=agente.chave):
                self.assertEqual(self.argv(agente), [
                    "agy", "--agent", f"fuzkrigo-{agente.chave}", "--model", agente.modelo,
                    "--dangerously-skip-permissions", "-i", "Leia .orquestra/42/tarefa.md e responda OK.",
                ])

    def test_antigravity_nao_grava_texto_de_papel(self):
        agente = AGENTES["docstrings"]
        contexto = self.contexto(agente)
        self.assertEqual(perfis.gravar_texto_do_papel(agente, contexto, "x"), {})
        self.assertFalse(contexto.pasta_textos.exists())

    def test_agent_md_com_o_cabecalho_certo_e_o_corpo_do_papel(self):
        agente = AGENTES["docstrings"]
        conteudo = perfis.arquivo_de_agente_agy(agente, RAIZ)
        cabecalho = (
            "---\nname: fuzkrigo-docstrings\n"
            f"description: {perfis.DESCRICAO_DO_AGENTE_AGY}\n"
            "tools:\n  - read_file\n  - edit_file\n  - write_file\n"
            "mcpServers: []\nmainAgent: true\nsubagent: false\n---\n"
        )
        self.assertTrue(conteudo.startswith(cabecalho), conteudo[:300])
        corpo = conteudo[len(cabecalho):]
        self.assertTrue(corpo.endswith("\n"))
        self.assertEqual(corpo[:-1], papel.texto_do_papel(agente, RAIZ))

    def test_ferramentas_do_pesquisador_no_agent_md(self):
        conteudo = perfis.arquivo_de_agente_agy(AGENTES["pesquisador"], RAIZ)
        self.assertIn("tools:\n  - read_file\n  - write_file\n  - search_web\n", conteudo)

    def test_agent_md_so_para_agente_do_antigravity(self):
        for chave in ("qa", "backend"):
            with self.assertRaises(perfis.PerfilInvalido):
                perfis.arquivo_de_agente_agy(AGENTES[chave], RAIZ)

    def agent_md(self):
        return Path(self.pasta).joinpath(*perfis.partes_do_agente_agy(AGENTES["docstrings"]))

    def test_o_agent_md_mora_em_gemini_config_agents(self):
        self.assertEqual(perfis.partes_do_agente_agy(AGENTES["docstrings"]),
                         (".gemini", "config", "agents", "fuzkrigo-docstrings", "agent.md"))

    def test_gravacao_atomica_com_sha256_conferido(self):
        agente = AGENTES["docstrings"]
        sha = perfis.gravar_agente_agy(agente, RAIZ, self.pasta)
        arquivo = self.agent_md()
        dados = arquivo.read_bytes()
        self.assertEqual(sha, hashlib.sha256(dados).hexdigest())
        self.assertEqual(dados.decode("utf-8"), perfis.arquivo_de_agente_agy(agente, RAIZ))
        self.assertNotIn(b"\r", dados)
        self.assertEqual([p.name for p in arquivo.parent.iterdir()], ["agent.md"])

    def test_regravar_substitui_o_arquivo_que_o_agente_alterou(self):
        agente = AGENTES["docstrings"]
        perfis.gravar_agente_agy(agente, RAIZ, self.pasta)
        arquivo = self.agent_md()
        arquivo.write_text("adulterado", encoding="utf-8")
        sha = perfis.gravar_agente_agy(agente, RAIZ, self.pasta)
        self.assertEqual(sha, hashlib.sha256(arquivo.read_bytes()).hexdigest())
        self.assertNotIn("adulterado", arquivo.read_text(encoding="utf-8"))

    def test_falha_na_troca_preserva_o_arquivo_e_nao_deixa_temporario(self):
        agente = AGENTES["docstrings"]
        perfis.gravar_agente_agy(agente, RAIZ, self.pasta)
        arquivo = self.agent_md()
        antes = arquivo.read_bytes()
        with mock.patch("roteador.escrita.os.replace", side_effect=OSError("disco cheio")):
            with self.assertRaises(escrita.EscritaRecusada):
                perfis.gravar_agente_agy(agente, RAIZ, self.pasta)
        self.assertEqual(arquivo.read_bytes(), antes)
        self.assertEqual([p.name for p in arquivo.parent.iterdir()], ["agent.md"])

    @unittest.skipUnless(PODE_CRIAR_LINK, "link simbólico / symlink")
    def test_link_no_lugar_de_gemini_e_recusado_e_nada_e_gravado_fora(self):
        fora = Path(self.pasta) / "fora"
        fora.mkdir()
        (Path(self.pasta) / ".gemini").symlink_to(fora)
        with self.assertRaises(escrita.EscritaRecusada):
            perfis.gravar_agente_agy(AGENTES["docstrings"], RAIZ, self.pasta)
        self.assertEqual(list(fora.iterdir()), [])

    def test_so_o_antigravity_tem_agent_md_para_gravar(self):
        with self.assertRaises(perfis.PerfilInvalido):
            perfis.gravar_agente_agy(AGENTES["qa"], RAIZ, self.pasta)


def recusa(testcase, **mudancas):
    """Contexto com o campo fora da regra reprova antes de montar nada.
    A context with the field out of the rule fails before anything is built."""
    with testcase.assertRaises(perfis.PerfilInvalido) as erro:
        contexto_para(AGENTES["qa"], testcase.pasta, **mudancas)
    (campo,) = mudancas
    testcase.assertIn(f"'{campo}'", str(erro.exception))


class ContextoInvalido(Base):
    def test_contexto_valido_nos_limites(self):
        agente = AGENTES["qa"]
        for mudanca in (
            {"issue": "a" * 32}, {"issue": "7"}, {"issue": "a-b-1"}, {"rodada": 1}, {"rodada": 99},
            {"tarefa": "T-001"}, {"tarefa": "T-12345"}, {"prompt_inicial": "x" * 500},
            {"no": "qa-conferencia"},
        ):
            with self.subTest(mudanca=mudanca):
                self.assertIsInstance(contexto_para(agente, self.pasta, **mudanca), perfis.Contexto)

    def test_issue_fora_da_regra(self):
        for valor in ("a;b", "a b", "a$(id)", "a\nb", "42\n", "", "-a", "a" * 33, "a/b", "a`x`", 42, None):
            with self.subTest(valor=valor):
                recusa(self, issue=valor)

    def test_no_fora_da_regra(self):
        for valor in ("a;b", "a b", "", "a\n", "../x", 7):
            with self.subTest(valor=valor):
                recusa(self, no=valor)

    def test_tarefa_errada(self):
        for valor in ("T-1", "t-001", "T-001\n", "T-00a", "T-٠٠١", "T001", "T-001 ", 1):
            with self.subTest(valor=valor):
                recusa(self, tarefa=valor)

    def test_rodada_booleana_zero_ou_fora_da_faixa(self):
        for valor in (True, False, 0, -1, 100, "1", 1.0, None):
            with self.subTest(valor=valor):
                recusa(self, rodada=valor)

    def test_prompt_inicial_com_controle_ou_grande_demais(self):
        for valor in ("a\nb", "a\rb", "a\tb", "a\x00b", "a\x1bb", "a\x7fb", "a\x85b",
                      "a b", "x" * 501, "", 5, None):
            with self.subTest(valor=valor):
                recusa(self, prompt_inicial=valor)

    def test_id_de_sessao_que_nao_e_uuid(self):
        for valor in ("abc", "1234", str(uuid.uuid4()) + "\n", str(uuid.uuid4()).replace("-", ""),
                      "{" + str(uuid.uuid4()) + "}", 5):
            with self.subTest(valor=valor):
                recusa(self, id_sessao=valor)

    def test_home_e_pasta_de_textos_precisam_ser_caminho_absoluto_sem_controle(self):
        for campo in ("home", "pasta_textos"):
            for valor in (Path("relativo/x"), "texto", Path(self.pasta) / "a\nb", None):
                with self.subTest(campo=campo, valor=valor):
                    recusa(self, **{campo: valor})

    def test_contexto_e_imutavel(self):
        contexto = contexto_para(AGENTES["qa"], self.pasta)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            contexto.rodada = 2

    def test_copia_com_campo_invalido_tambem_reprova(self):
        contexto = contexto_para(AGENTES["qa"], self.pasta)
        with self.assertRaises(perfis.PerfilInvalido):
            dataclasses.replace(contexto, rodada=True)


if __name__ == "__main__":
    unittest.main()
