"""A saída da issue: a pergunta da documentação, o Gate e os commits (R16, R17, R18; D3).
The issue's exit: the documentation question, the Gate and the commits (R16, R17, R18; D3).
"""
from roteador import escrita, mensagens
from roteador.limpeza import linha_segura

TITULO_DA_DOCUMENTACAO = "Estrutura do projeto"
TITULO_DO_GATE = "Gate falhou"
TITULO_DAS_TAREFAS = "Digite as tarefas a devolver (T-xxx separadas por espaço)"
TITULO_DO_COMMIT = "Bloco de commit"
LINHAS_DA_SAIDA = 30
PARAR = "Parar a issue aqui"


class Saida:
    def __init__(self, amb, voltas):
        self.amb = amb
        self.voltas = voltas

    def documentacao(self):
        """D3: a estrutura mudou? Devolve 'sim', 'nao' ou None se o usuário parou.
        D3: did the structure change? Returns 'sim', 'nao' or None if the user stopped."""
        opcoes = {"sim": "Sim: o agente de documentação roda", "nao": "Não: pular a documentação", "parar": PARAR}
        resposta = self.amb.perguntar(
            TITULO_DA_DOCUMENTACAO, ["A estrutura do projeto mudou nesta issue?"], opcoes,
        )
        if resposta == "parar":
            self.amb.parar("pergunta da documentação")
            return None
        return resposta

    # -- Gate (R17) --

    def gate(self):
        """True com a saída 0 (segue para os commits); False se parou, devolveu ou vai rodar de novo.
        True with exit 0 (goes on to the commits); False if it stopped, gave back or will run again."""
        amb = self.amb
        codigo, saida = amb.git.gate()
        amb.evento("gate", codigo=codigo)
        if codigo == 0:
            return True
        linhas = [linha_segura(linha, 200) for linha in saida.splitlines()][-LINHAS_DA_SAIDA:]
        cabecalho = f"O Gate saiu com código {codigo}. O fim da saída:"
        opcoes = {
            "rodar_de_novo": "Rodar o Gate de novo", "devolver": "Devolver tarefas aos executores",
            "parar": PARAR,
        }
        while True:
            resposta = amb.perguntar(TITULO_DO_GATE, [cabecalho, *linhas], opcoes)
            if resposta == "parar":
                amb.parar("gate falhou")
            elif resposta == "devolver" and not self._devolver(linhas):
                continue
            return False

    def _pedir_tarefas(self):
        """As tarefas digitadas, só se todas estiverem no plano / The typed tasks, only if all are in the plan."""
        tokens = self.amb.interface.pedir_texto(TITULO_DAS_TAREFAS).split()
        if not tokens or any(token not in self.amb.ids_do_plano for token in tokens):
            return None
        return list(dict.fromkeys(tokens))

    def _devolver(self, linhas):
        """False se o texto não vale (a pergunta volta); True se devolveu ou o usuário parou.
        False if the text is not valid (the question comes back); True if it gave back or the user stopped."""
        amb, d = self.amb, self.amb.d
        tarefas = self._pedir_tarefas()
        if tarefas is None:
            return False
        d["rodadas"]["gate|"] = d["rodadas"].get("gate|", 0) + 1
        relativo = mensagens.arquivo_do_gate(d["rodadas"]["gate|"])
        escrita.gravar(amb.worktree_da_issue, relativo, mensagens.relatorio_do_gate(linhas))
        if not self.voltas.por_gate(tarefas, str(amb.worktree_da_issue / relativo)):
            d["rodadas"]["gate|"] -= 1
            amb.salvar()
        return True

    # -- commits (R18) --

    def commits(self):
        """Um bloco por vez; guarda o ponto em `bloco`. True quando acabaram; False se parou.
        One block at a time; keeps the point in `bloco`. True when done; False if it stopped."""
        amb, d = self.amb, self.amb.d
        blocos = amb.git.blocos_de_commit()
        opcoes = {
            "digitar": "Você digita os comandos", "executar": "O roteador executa", "pular": "Pular este bloco",
            "parar": PARAR,
        }
        while d["bloco"] < len(blocos):
            bloco = blocos[d["bloco"]]
            titulo = f"{TITULO_DO_COMMIT} {d['bloco'] + 1} de {len(blocos)}"
            resposta = amb.perguntar(titulo, [bloco.titulo, *bloco.comandos], opcoes)
            if resposta == "parar":
                amb.parar("commits")
                return False
            if resposta == "executar":
                self._executar(bloco)
            amb.evento("commit", bloco=d["bloco"], acao=resposta)
            d["bloco"] += 1
            amb.salvar()
        return True

    def _executar(self, bloco):
        """Marca a ação antes e apaga depois: uma queda no meio chama o usuário na retomada (R20).
        Marks the action before and clears it after: a crash in the middle calls the user on resumption (R20)."""
        d = self.amb.d
        d["acao"] = {"tipo": "commit", "janela": str(d["bloco"])}
        self.amb.salvar()
        self.amb.git.executar_commit(bloco)
        d["acao"] = None
