"""O núcleo do roteador: decide o próximo passo de uma issue a partir das entregas.
The router core: decides a issue's next step from the deliveries.

O roteador é a única peça privilegiada do desenho (I3, I5, I6, I7): o agente informa e ele
decide. Aqui moram a ordem das etapas, as rodadas dos executores, as voltas, a espera pela
entrega e as perguntas ao usuário nos limites. Tudo o que é de fora (janelas, git, plano,
terminal, relógio) entra por interface. Toda decisão é gravada no estado antes do efeito
seguinte.
The router is the design's only privileged piece (I3, I5, I6, I7): the agent reports and it
decides. Here live the step order, the executors' rounds, the give-backs, the wait for the
delivery and the questions to the user at the limits. Everything outside (windows, git, plan,
terminal, clock) comes in through an interface. Every decision is recorded in the state
before the next effect.
"""
from roteador import espera
from roteador.ambiente import Ambiente
from roteador.entrega import texto_dos_erros
from roteador.executores import Executores
from roteador.fechamento import Fechamento
from roteador.intervencoes import Intervencoes
from roteador.janelas import Janelas
from roteador.juncao import Juncao
from roteador.pedidos import Pedidos
from roteador.retomada import Retomada
from roteador.saida import Saida
from roteador.validacao import Validacao
from roteador.voltas import Voltas

FIM = "fim"
INTERVALO_S = 1.0
TITULO_DO_PRAZO = "Prazo estourado"
TITULO_DAS_INVALIDAS = "Entregas inválidas seguidas"


class Roteador:
    def __init__(self, issue, repo, catalogo, nos, grafo, estado, adaptador, git,
                 planejador, interface, relogio, raiz_textos, home, ai_jail, conferir_perfil):
        self.amb = Ambiente(issue, repo, catalogo, nos, grafo, estado, adaptador, git,
                            planejador, interface, relogio, raiz_textos, home, ai_jail,
                            conferir_perfil)
        amb = self.amb
        self.janelas = Janelas(amb)
        self.voltas = Voltas(amb, self.janelas)
        self.fechamento = Fechamento(amb, self.janelas)
        self.pedidos = Pedidos(amb, self.janelas)
        self.executores = Executores(amb, self.janelas, self.voltas, self._avancar)
        self.intervencoes = Intervencoes(amb, self.janelas, self.voltas, self.executores)
        self.validacao = Validacao(amb, self.janelas, self._avancar)
        self.juncao = Juncao(amb, self.janelas, self._avancar)
        self.saida = Saida(amb, self.voltas)
        self.retomada = Retomada(amb, self.janelas)
        self._conferido = False

    @property
    def etapa(self):
        return self.amb.d["etapa"]

    @property
    def fase(self):
        return self.amb.d["fase"]

    @property
    def dados(self):
        return self.amb.d

    def liberar(self):
        """Tira o roteador do estado de parada; o próximo `passo` continua do mesmo ponto.
        Takes the router out of the stopped state; the next `passo` continues from the same point."""
        if self.amb.d["parada"] is not None:
            self.amb.d["parada"] = None
            self.amb.evento("retomou")
            self.amb.salvar()

    def rodar(self):
        """Chama `passo` até a issue acabar ou parar; devolve 'concluida' ou 'parada'.
        Calls `passo` until the issue ends or stops; returns 'concluida' or 'parada'."""
        self.amb.estado.travar()
        try:
            self.liberar()
            while self.passo():
                pass
        finally:
            self.amb.estado.destravar()
        return "concluida" if self.etapa == FIM else "parada"

    def passo(self):
        """Uma decisão. False quando a issue acabou ou parou / One decision. False when the issue ended or stopped."""
        d = self.amb.d
        if d["parada"] is not None or d["etapa"] == FIM:
            return False
        if d["acao"] is not None:
            self.retomada.resolver_acao()
            return d["parada"] is None
        if not self._conferido:
            self._conferido = self.retomada.conferir_janelas()
            if not self._conferido:
                return False
        if self.intervencoes.iniciar_da_fila() or self.janelas.enviar_pendentes():
            return True
        if d["esperando"]:
            self._esperar()
        else:
            self._continuar_etapa()
        return d["parada"] is None

    # -- espera e entregas / waiting and deliveries --

    def _esperar(self):
        d = self.amb.d
        for job in list(d["esperando"]):
            janela = d["janelas"][job["janela"]]
            resultado = espera.avaliar(self.amb, job, janela)
            if resultado is not None:
                self._tratar(job, janela, resultado)
                return
        self.amb.relogio.dormir(INTERVALO_S)

    def _tratar(self, job, janela, resultado):
        if resultado[0] == "valida":
            self._aceitar(job, janela, resultado[1])
        elif resultado[0] == "invalida":
            self._entrega_invalida(job, janela, resultado[1], resultado[2])
        else:
            self._prazo(job, janela)

    def _prazo(self, job, janela):
        amb = self.amb
        minutos = amb.catalogo[job["agente"]].prazo_min
        opcoes = {"esperar": f"Esperar mais {minutos} minutos", "parar": "Parar a issue aqui"}
        linhas = [f"O agente {job['agente']} ficou {minutos} minutos sem entregar ({job['no']})."]
        resposta = amb.interface.perguntar(TITULO_DO_PRAZO, linhas, opcoes)
        amb.evento("prazo", agente=job["agente"], no=job["no"], resposta=resposta)
        if resposta == "esperar":
            janela["momento"] = amb.relogio.agora()
            amb.salvar()
        else:
            amb.parar(f"prazo estourado para {job['agente']} em {job['no']}")

    def _entrega_invalida(self, job, janela, erros, assinatura):
        amb, d = self.amb, self.amb.d
        limite = amb.grafo.limites.erros_de_entrega_seguidos
        seguidos = d["erros_de_entrega"].get(job["janela"], 0) + 1
        if seguidos >= limite and not self._dar_mais_uma_chance(job, seguidos):
            return
        d["erros_de_entrega"][job["janela"]] = 0 if seguidos >= limite else seguidos
        self.janelas.pedir_continuacao_por_erros(job, seguidos, texto_dos_erros(erros), assinatura)
        amb.evento("entrega_invalida", janela=job["janela"], no=job["no"], tarefa=job["tarefa"],
                   rodada=job["rodada"], erros=len(erros))
        amb.salvar()

    def _dar_mais_uma_chance(self, job, seguidos):
        """Pergunta ao usuário depois de erros demais; False se ele mandou parar.
        Asks the user after too many errors; False if they said to stop."""
        amb = self.amb
        opcoes = {"mais_uma_chance": "Dar mais uma chance ao agente", "parar": "Parar a issue aqui"}
        alvo = f"{job['no']} {job['tarefa']}" if job["tarefa"] else job["no"]
        linhas = [f"{seguidos} entregas inválidas seguidas de {job['agente']} ({alvo})."]
        resposta = amb.interface.perguntar(TITULO_DAS_INVALIDAS, linhas, opcoes)
        amb.evento("pergunta", titulo=TITULO_DAS_INVALIDAS, resposta=resposta)
        if resposta == "parar":
            amb.parar(f"entregas inválidas seguidas de {job['agente']} em {job['no']}")
            return False
        return True

    def _aceitar(self, job, janela, entrega):
        """Uma entrega válida. Pedido e pergunta ao usuário vêm antes do destino do nó.
        A valid delivery. A request and a question to the user come before the node's destination."""
        amb, d = self.amb, self.amb.d
        if job["janela"] in d["erros_de_entrega"]:
            d["erros_de_entrega"][job["janela"]] = 0
        amb.evento("entrega", no=job["no"], agente=job["agente"], tarefa=job["tarefa"],
                   rodada=job["rodada"], status=entrega["status"], resumo=entrega["resumo"])
        if entrega["pedidos"]:
            self.pedidos.abrir(job, janela, entrega)
        elif entrega["status"] == "precisa_de_voce":
            self.intervencoes.precisa_de_voce(job, janela, entrega)
        elif entrega["status"] == "bloqueado":
            self.intervencoes.bloqueado(job, janela, entrega)
        else:
            self._entrega_final(job, janela, entrega)

    def _entrega_final(self, job, janela, entrega):
        """Para onde vai a entrega: pedido atendido, consulta, bloqueio, volta ou o fluxo normal.
        Where the delivery goes: request served, consultation, block, give-back or the normal flow."""
        grupo = self.pedidos.grupo_de(job)
        if grupo:
            concluido = self.pedidos.atendido(job, janela, grupo, entrega)
            if concluido and concluido["destino"] == "consulta":
                self.voltas.consulta_respondida(concluido)
        elif self.intervencoes.no_do_contrato(job):
            self.intervencoes.contrato_entregue(job)
            self.fechamento.entrega_final(job)
        elif job["no"] == "consulta":
            self.voltas.consulta_entregue(job)
        elif entrega["status"] == "reprovado":
            self.voltas.por_reprovacao(job, janela, entrega)
        elif job["no"] == "executor":
            self.executores.entregou(job, janela)
        else:
            self._concluir_no(job, entrega)

    def _concluir_no(self, job, entrega):
        """A entrega final de um nó que não é de executor: fecha a janela e avança a etapa.
        O Integrador não avança: a junção roda de novo.
        The final delivery of a non-executor node: closes the window and advances the step.
        The Integrator does not advance: the join runs again."""
        d = self.amb.d
        d["esperando"].remove(job)
        if entrega["status"] == "aprovado":
            d["reprovacoes"] = {}
            if job["no"] == self.amb.grafo.executores_ao_aprovar:
                self.fechamento.executores()
        self.fechamento.entrega_final(job)
        if job["no"] == "integracao":
            self.amb.salvar()
        else:
            self._avancar()

    # -- etapas / steps --

    def _avancar(self):
        d, grafo = self.amb.d, self.amb.grafo
        if d["etapa"] == "juncao" and d["volta_ativa"]:
            proxima = grafo.recomeco
            d["volta_ativa"] = False
        else:
            proxima = grafo.seguinte(d["etapa"]) or FIM
        d["etapa"], d["fase"] = proxima, "inicio"
        if proxima == FIM:
            self.fechamento.fim_da_issue()
        self.amb.salvar()

    def _continuar_etapa(self):
        """Sem nada esperando: começa a etapa nova ou retoma a que parou numa pergunta.
        Nothing waiting: starts the new step or resumes the one that stopped at a question."""
        amb, d = self.amb, self.amb.d
        nome = d["etapa"]
        repetida = nome in d["snapshots"]
        if d["fase"] == "inicio":
            d["fase"] = "andamento"
            amb.evento("etapa", etapa=nome)
            amb.salvar()
            d["snapshots"][nome] = amb.git.snapshot(nome)
            amb.salvar()
        elif amb.grafo.etapas[nome].tipo == "agente" and nome != "documentacao":
            raise RuntimeError(f"estado incoerente: etapa {nome} em andamento sem nada esperando")
        self._executar_etapa(nome, repetida)

    def _executar_etapa(self, nome, repetida):
        etapa = self.amb.grafo.etapas[nome]
        if nome == "validar-faixas":
            self.validacao.executar()
        elif nome == "executores":
            self.executores.iniciar()
        elif nome == "juncao":
            self.juncao.executar()
        elif nome == "documentacao":
            self._documentacao()
        elif nome == "gate":
            if self.saida.gate():
                self._avancar()
        elif nome == "commits":
            if self.saida.commits():
                self._avancar()
        else:
            self._iniciar_agente(etapa, repetida)

    def _documentacao(self):
        """D3: a pergunta primeiro; com 'sim' o agente de documentação roda / D3: the question first; with 'sim' the documentation agent runs."""
        resposta = self.saida.documentacao()
        if resposta == "nao":
            self._avancar()
        elif resposta == "sim":
            etapa = self.amb.grafo.etapas["documentacao"]
            agente = self.amb.nos[etapa.no].agentes[0]
            self._iniciar_agente(etapa, self.amb.d["rodadas"].get(f"{agente}|", 0) > 0)

    def _iniciar_agente(self, etapa, repetida):
        agente = self.amb.nos[etapa.no].agentes[0]
        self.janelas.preparar_rodada(
            agente, agente, etapa.no, None, self.amb.worktree_da_issue, None,
            "de_novo" if repetida else "inicial",
        )
