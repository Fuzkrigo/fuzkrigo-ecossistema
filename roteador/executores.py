"""Executores: uma janela por faixa, as tarefas em ordem e a conferência da faixa (R2, R3).
Executors: one window per lane, the tasks in order and the lane check (R2, R3).
"""
from pathlib import Path


class Executores:
    def __init__(self, amb, janelas, voltas, avancar):
        self.amb = amb
        self.janelas = janelas
        self.voltas = voltas
        self.avancar = avancar

    def iniciar(self):
        """Prepara as faixas (ou a volta delas) e despacha a primeira tarefa de cada uma.
        Prepares the lanes (or their give-back) and dispatches each one's first task."""
        amb, d = self.amb, self.amb.d
        if not d["faixas"]:
            self._registrar(amb.git.preparar_faixas(amb.plano))
        elif d["volta_ativa"]:
            for faixa, dados in d["faixas"].items():
                if dados["fila"]:
                    pasta = amb.git.preparar_volta(faixa)
                    amb.estado.conferir_worktree(pasta)
                    dados["worktree"] = str(pasta)
        amb.salvar()
        for faixa, dados in d["faixas"].items():
            if dados["fila"]:
                self.despachar(faixa)

    def _registrar(self, pastas):
        amb = self.amb
        if set(pastas) != set(amb.plano.faixas):
            raise RuntimeError("o git devolveu worktrees para faixas diferentes das do plano")
        for faixa, pasta in pastas.items():
            amb.estado.conferir_worktree(pasta)
            amb.d["faixas"][faixa] = {
                "agente": amb.plano.agente_da_faixa(faixa), "worktree": str(pasta),
                "fila": list(amb.plano.faixas[faixa]), "feitas": [], "relatorios": {},
            }

    def despachar(self, faixa):
        """A próxima tarefa da fila, com os relatórios que ela tiver / The next queued task, with any reports it has."""
        dados = self.amb.d["faixas"][faixa]
        tarefa = dados["fila"][0]
        relatorios = dados["relatorios"].get(tarefa)
        if relatorios:
            motivo = "volta"
        else:
            motivo, relatorios = ("tarefa_seguinte" if dados["feitas"] else "inicial"), ()
        self.janelas.preparar_rodada(
            f"executor-{faixa}", dados["agente"], "executor", tarefa, Path(dados["worktree"]),
            faixa, motivo, relatorios,
        )

    def entregou(self, job, janela):
        """Um `concluido` do executor: confere a faixa e segue com a fila ou a etapa.
        An executor `concluido`: checks the lane and goes on with the queue or the step."""
        amb, d = self.amb, self.amb.d
        faixa, tarefa = janela["faixa"], job["tarefa"]
        dados = d["faixas"][faixa]
        problemas = amb.git.conferir_faixa(faixa, tuple(dados["feitas"] + [tarefa]))
        if problemas:
            amb.evento("problema_de_faixa", faixa=faixa, tarefa=tarefa)
            self.voltas.por_faixa(job, janela, problemas)
            return
        dados["fila"].remove(tarefa)
        dados["feitas"].append(tarefa)
        dados["relatorios"].pop(tarefa, None)
        d["esperando"].remove(job)
        if dados["fila"]:
            self.despachar(faixa)
        elif not d["esperando"]:
            self.avancar()
        else:
            amb.salvar()
