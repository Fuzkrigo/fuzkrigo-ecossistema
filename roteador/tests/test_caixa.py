"""Testes da conferência do perfil do ai-jail (briefing 2d-5a, seção 1.3, "Resultado das sondas").
Tests for the ai-jail profile check (briefing 2d-5a, section 1.3, "Probe results").

Sem perfil, o `ai-jail` abre a tela de configuração e a janela trava; com GitHub, SSH ou rede
abertos, cai a regra de segurança do ecossistema. O JSON de exemplo é o das sondas S2 e S4.
Without a profile, `ai-jail` opens the configuration screen and the window hangs; with GitHub,
SSH or open network, the ecosystem's security rule falls. The sample JSON is from probes S2 and S4.
"""
import copy
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from roteador import caixa

AI_JAIL = Path("/opt/fake/ai-jail")

BOM = {
    "version": "3.3.0", "schema_version": 1,
    "project": {"canonical_path": "/p", "policy_path": "/p", "profile_present": True},
    "harnesses": [{"name": "codex", "onboarding_complete": True}],
    "grants": {
        "restricted": ["unrestricted_network", "full_ssh", "full_github", "inherit_environment"],
        "allowed": ["filtered_hosts", "agent_state", "read_only_directories"],
        "open": [],
    },
    "requests": {"approved": [], "pending": []},
    "blockers": [],
}


def com(**mudancas):
    """O JSON bom com campos trocados; `caminho.a.b` troca o filho / The good JSON with changed fields."""
    dados = copy.deepcopy(BOM)
    for caminho, valor in mudancas.items():
        *pais, folha = caminho.split("__")
        alvo = dados
        for pai in pais:
            alvo = alvo[pai]
        alvo[folha] = valor
    return dados


class ExecutorFalso:
    def __init__(self, saida=None, excecao=None, codigo=0, stdout=None):
        self.saida = saida
        self.excecao = excecao
        self.codigo = codigo
        self.stdout = stdout
        self.chamadas = []

    def __call__(self, argv, **opcoes):
        self.chamadas.append((argv, opcoes))
        if self.excecao:
            raise self.excecao
        texto = self.stdout if self.stdout is not None else json.dumps(self.saida)
        return subprocess.CompletedProcess(argv, self.codigo, texto, "texto humano no stderr")


class PerfilDaCaixa(unittest.TestCase):
    def conferir(self, executor, cli="codex", pasta=Path("/p")):
        return caixa.conferir_perfil(AI_JAIL, pasta, cli, executar=executor)

    def recusa(self, executor, cli="codex", texto=None):
        with self.assertRaises(caixa.PerfilDaCaixa) as contexto:
            self.conferir(executor, cli)
        if texto:
            self.assertIn(texto, str(contexto.exception))
        return str(contexto.exception)

    def test_perfil_bom_passa(self):
        self.assertIsNone(self.conferir(ExecutorFalso(BOM)))

    def test_o_comando_e_o_status_json_com_o_harness_na_pasta_sem_terminal_e_com_prazo(self):
        executor = ExecutorFalso(BOM)
        self.conferir(executor, pasta=Path("/proj"))
        (argv, opcoes), = executor.chamadas
        self.assertEqual(argv, [str(AI_JAIL), "status", "--json", "--harness", "codex"])
        self.assertEqual(opcoes["cwd"], Path("/proj"))
        self.assertEqual(opcoes["stdin"], subprocess.DEVNULL)
        self.assertEqual(opcoes["timeout"], 30)
        self.assertTrue(opcoes["capture_output"])
        self.assertTrue(opcoes["text"])

    def test_agy_confere_o_harness_antigravity(self):
        bom = com(harnesses=[{"name": "antigravity", "onboarding_complete": True}])
        executor = ExecutorFalso(bom)
        self.conferir(executor, cli="agy")
        self.assertEqual(executor.chamadas[0][0][-2:], ["--harness", "agy"])

    def test_perfil_ausente(self):
        self.recusa(ExecutorFalso(com(project__profile_present=False)), texto="perfil")

    def test_harness_com_onboarding_ausente_ou_nulo_e_recusado(self):
        for harness in ({"name": "codex"}, {"name": "codex", "onboarding_complete": None}):
            with self.subTest(harness=harness):
                self.recusa(ExecutorFalso(com(harnesses=[harness])), texto="onboarding")

    def test_harness_sem_onboarding(self):
        dados = com(harnesses=[{"name": "codex", "onboarding_complete": False}])
        self.recusa(ExecutorFalso(dados), texto="onboarding")

    def test_nenhum_harness(self):
        self.recusa(ExecutorFalso(com(harnesses=[])))

    def test_harness_de_outro_programa_nao_vale(self):
        dados = com(harnesses=[{"name": "claude", "onboarding_complete": True}])
        self.recusa(ExecutorFalso(dados))

    def test_blocker(self):
        self.recusa(ExecutorFalso(com(blockers=["algo"])), texto="blockers")

    def test_versao_do_esquema_diferente(self):
        self.recusa(ExecutorFalso(com(schema_version=2)), texto="schema_version")

    def test_github_ssh_ou_rede_fora_de_restricted_reprovam(self):
        for grant in ("full_github", "full_ssh", "unrestricted_network"):
            with self.subTest(grant=grant):
                restritos = [g for g in BOM["grants"]["restricted"] if g != grant]
                self.recusa(ExecutorFalso(com(grants__restricted=restritos)), texto=grant)

    def test_aberto_em_open_tambem_reprova(self):
        dados = com(grants__restricted=["full_ssh", "unrestricted_network"],
                    grants__open=["full_github"])
        self.recusa(ExecutorFalso(dados), texto="full_github")

    def test_json_quebrado(self):
        self.recusa(ExecutorFalso(stdout="{isto nao e json"), texto="JSON")

    def test_json_que_nao_e_objeto(self):
        self.recusa(ExecutorFalso(stdout="[1, 2]"))

    def test_campos_faltando_viram_recusa_e_nao_keyerror(self):
        for faltando in ("project", "harnesses", "grants", "blockers", "schema_version"):
            with self.subTest(faltando=faltando):
                dados = copy.deepcopy(BOM)
                del dados[faltando]
                self.recusa(ExecutorFalso(dados))

    def test_tipos_trocados_viram_recusa(self):
        for dados in (com(project=[]), com(harnesses={}), com(grants=5), com(harnesses=[1]),
                      com(grants__restricted="full_ssh")):
            with self.subTest(dados=str(dados)[:60]):
                self.recusa(ExecutorFalso(dados))

    def test_prazo_esgotado(self):
        erro = subprocess.TimeoutExpired("ai-jail", 30)
        self.recusa(ExecutorFalso(excecao=erro), texto="30")

    def test_programa_que_nao_executa(self):
        self.recusa(ExecutorFalso(excecao=FileNotFoundError("sem ai-jail")))

    def test_saida_diferente_de_zero(self):
        self.recusa(ExecutorFalso(BOM, codigo=3), texto="3")

    def test_a_mensagem_diz_como_gravar_o_perfil_e_sai_limpa(self):
        texto = self.recusa(ExecutorFalso(com(project__profile_present=False)))
        self.assertIn("ai-jail configure codex", texto)
        self.assertIn(str(Path("/p")), texto)
        self.assertNotRegex(texto, r"[\x00-\x1f\x7f-\x9f]")

    def test_a_instrucao_do_antigravity_usa_o_nome_do_harness(self):
        dados = com(project__profile_present=False,
                    harnesses=[{"name": "antigravity", "onboarding_complete": True}])
        self.assertIn("ai-jail configure antigravity", self.recusa(ExecutorFalso(dados), cli="agy"))

    def test_pasta_com_controle_sai_limpa_na_mensagem(self):
        executor = ExecutorFalso(com(project__profile_present=False))
        with self.assertRaises(caixa.PerfilDaCaixa) as contexto:
            self.conferir(executor, pasta=Path("/p/a\x1b[31mb"))
        self.assertNotIn("\x1b", str(contexto.exception))


@unittest.skipUnless(os.name == "posix", "script de shell / shell script")
class ComProcessoDeVerdade(unittest.TestCase):
    """O `executar` padrão (`subprocess.run`) com um ai-jail falso de shell.
    The default `executar` (`subprocess.run`) with a fake shell ai-jail."""

    def test_roda_na_pasta_sem_stdin_e_le_so_o_stdout(self):
        with tempfile.TemporaryDirectory() as nome:
            base = Path(nome).resolve()
            falso = base / "ai-jail"
            falso.write_text(
                "#!/bin/sh\necho 'ruido humano' >&2\n"
                f"if [ -t 0 ]; then echo terminal >&2; exit 9; fi\n"
                f"cat <<'EOF'\n{json.dumps(com(project__canonical_path=''))}\nEOF\n",
                encoding="utf-8",
            )
            falso.chmod(falso.stat().st_mode | stat.S_IXUSR)
            self.assertIsNone(caixa.conferir_perfil(falso, base, "codex"))


if __name__ == "__main__":
    unittest.main()
