"""Janelas dos agentes: preparar a rodada, abrir, digitar e fechar (R1, R2, R15; invariante I6).
Agent windows: preparing the round, opening, typing and closing (R1, R2, R15; invariant I6).

Preparar uma rodada decide e grava no estado (a instrução, a rodada nova, a tarefa
esperada); o efeito (abrir a janela ou digitar a linha) vem depois, em `enviar_pendentes`.
Antes de cada efeito o estado guarda a ação iniciada (`acao`) e depois a apaga: uma queda
no meio deixa a marca, e a retomada chama o usuário em vez de repetir às cegas (R20).
Preparing a round decides and records in the state (the instruction, the new round, the
expected delivery); the effect (opening the window or typing the line) comes afterwards,
in `enviar_pendentes`. Before each effect the state keeps the started action (`acao`) and
clears it afterwards: a crash in the middle leaves the mark, and the resumption calls the
user instead of blindly repeating (R20).
"""
from pathlib import Path

from roteador import escrita, lancador, mensagens

ESPERA_DE_PRONTO_S = 30.0


class Janelas:
    def __init__(self, amb):
        self.amb = amb
        # (janela, rodada) que já tiveram a digitação recusada: o evento sai uma vez por rodada.
        # Fica em memória (decisão de 07/12): depois de um reinício o evento pode repetir.
        # (window, round) whose typing was already refused: the event goes out once per round.
        # Kept in memory (decision of Dec 7): after a restart the event may repeat.
        self._bloqueadas = set()

    def preparar_rodada(self, chave, agente, no, tarefa, worktree, faixa, motivo,
                        relatorios=(), conflitos=(), resposta=None):
        """Grava a instrução e a rodada nova; a janela abre ou recebe a linha em `enviar_pendentes`.
        Devolve a `Rodada`. `resposta` é o texto do usuário, que vai para o arquivo de resposta.
        Writes the instruction and the new round; the window opens or gets the line in
        `enviar_pendentes`. Returns the `Rodada`. `resposta` is the user's text, which goes to
        the answer file."""
        amb, d = self.amb, self.amb.d
        chave_da_rodada = f"{agente}|{tarefa or ''}"
        rodada = mensagens.Rodada(amb.issue, no, agente, tarefa, d["rodadas"].get(chave_da_rodada, 0) + 1)
        self._gravar_arquivos(rodada, worktree, motivo, relatorios, conflitos, resposta)
        d["rodadas"][chave_da_rodada] = rodada.rodada
        linha = self._registrar_janela(chave, agente, no, tarefa, worktree, faixa)
        if linha:
            linha = (mensagens.linha_de_continuacao(rodada) if resposta is None
                     else mensagens.linha_de_resposta(rodada))
        d["esperando"].append({
            "janela": chave, "no": no, "agente": agente, "tarefa": tarefa, "rodada": rodada.rodada,
            "linha": linha or None, "invalida": None, "vista": None,
        })
        amb.salvar()
        return rodada

    def _gravar_arquivos(self, rodada, worktree, motivo, relatorios, conflitos, resposta):
        relatorios = tuple(relatorios)
        if resposta is not None:
            arquivo = mensagens.arquivo_de_resposta(rodada)
            escrita.gravar(worktree, arquivo, mensagens.resposta(rodada, resposta))
            relatorios = (*relatorios, arquivo)
        texto = mensagens.instrucao(
            rodada, motivo, mensagens.entradas_do_no(rodada.no), relatorios, conflitos,
        )
        escrita.gravar(worktree, mensagens.arquivo_de_instrucao(rodada), texto)

    def _registrar_janela(self, chave, agente, no, tarefa, worktree, faixa):
        """Reaproveita a janela viva (True: a rodada vai por linha) ou prepara uma nova (False).
        Reuses the live window (True: the round goes by line) or prepares a new one (False)."""
        amb, d = self.amb, self.amb.d
        janela = d["janelas"].get(chave)
        if janela and janela["worktree"] == str(worktree) and janela["ident"] is not None:
            janela.update(no=no, tarefa=tarefa)
            return True
        if janela and janela["ident"] is not None:
            # O git trocou a worktree da faixa: a janela antiga fica aberta e sem dono.
            # Registrar, para o usuário ver; fechar é do 2d-5.
            # Git changed the lane worktree: the old window stays open and ownerless.
            # Record it for the user to see; closing it is 2d-5.
            amb.evento("janela_abandonada", janela=chave, ident=janela["ident"])
        d["janelas"][chave] = {
            "agente": agente, "no": no, "tarefa": tarefa, "faixa": faixa, "worktree": str(worktree),
            "ident": None, "sessao": None, "momento": amb.relogio.agora(),
        }
        return False

    def nova_rodada(self, job, janela, motivo, relatorios=(), resposta=None):
        """Uma rodada nova para o mesmo agente, nó e tarefa, na janela e worktree dele.
        A new round for the same agent, node and task, in its window and worktree."""
        return self.preparar_rodada(
            job["janela"], job["agente"], job["no"], job["tarefa"], Path(janela["worktree"]),
            janela["faixa"], motivo, relatorios, resposta=resposta,
        )

    def enviar_pendentes(self):
        """Abre as janelas que faltam e digita as linhas pendentes; True se fez algo.
        Opens the missing windows and types the pending lines; True if it did anything."""
        feito = False
        for job in list(self.amb.d["esperando"]):
            janela = self.amb.d["janelas"][job["janela"]]
            if janela["ident"] is None:
                self._abrir(job, janela)
                feito = True
            elif job["linha"] is not None and self._digitar(job, janela):
                feito = True
        return feito

    def _iniciar_acao(self, tipo, job):
        self.amb.d["acao"] = {"tipo": tipo, "janela": job["janela"]}
        self.amb.salvar()

    def _abrir(self, job, janela):
        amb = self.amb
        rodada = amb.rodada_do(job)
        agente = amb.catalogo[job["agente"]]
        pasta = Path(janela["worktree"])
        linha, sessao, sha = lancador.abertura(
            agente, rodada, mensagens.prompt_inicial(rodada), amb.home,
            amb.estado.pasta / "textos", amb.raiz_textos, amb.ai_jail, pasta,
        )
        # Perfil do ai-jail (sem ele a janela trava) e sha256 do agent.md (2d-5a, 1.3 e 1.4).
        # Antes de `_iniciar_acao`: se recusar, não fica marca de ação e nada abriu.
        # ai-jail profile (without it the window hangs) and agent.md sha256 (2d-5a, 1.3 and 1.4).
        # Before `_iniciar_acao`: if it refuses, no action mark is left and nothing opened.
        lancador.conferir_antes_de_abrir(agente, amb.home, sha, amb.ai_jail, pasta, amb.conferir_perfil)
        sufixo = f"-{job['tarefa']}" if job["tarefa"] else ""
        titulo = f"{amb.issue}-{job['no']}-{job['agente']}{sufixo}"
        self._iniciar_acao("abrir", job)
        ident = amb.adaptador.abrir(titulo, pasta, linha)
        janela.update(ident=ident, sessao=sessao, momento=amb.relogio.agora())
        amb.d["acao"] = None
        amb.evento("abriu", janela=job["janela"], no=job["no"], agente=job["agente"],
                   tarefa=job["tarefa"], rodada=job["rodada"])
        amb.salvar()

    def _digitar(self, job, janela):
        amb = self.amb
        if not amb.adaptador.pronto(janela["ident"], ESPERA_DE_PRONTO_S):
            return False
        self._iniciar_acao("digitar", job)
        if not amb.adaptador.digitar(janela["ident"], job["linha"]):
            self._digitacao_recusada(job)
            return False
        job["linha"] = None
        janela["momento"] = amb.relogio.agora()
        amb.d["acao"] = None
        amb.evento("digitou", janela=job["janela"], no=job["no"], agente=job["agente"],
                   tarefa=job["tarefa"], rodada=job["rodada"])
        amb.salvar()
        return True

    def _digitacao_recusada(self, job):
        """A plataforma recusou (o Orca com um menu na tela): a linha fica pendente e a marca de ação
        sai, porque nada foi digitado. O prazo do nó continua contando e chama o usuário se a tela
        não liberar.
        The platform refused (Orca with a menu on screen): the line stays pending and the action
        mark goes, because nothing was typed. The node deadline keeps counting and calls the user
        if the screen does not clear."""
        amb = self.amb
        amb.d["acao"] = None
        chave = (job["janela"], job["rodada"])
        if chave not in self._bloqueadas:
            self._bloqueadas.add(chave)
            amb.evento("janela_bloqueada", janela=job["janela"], no=job["no"], agente=job["agente"],
                       tarefa=job["tarefa"], rodada=job["rodada"])
        amb.salvar()

    def fechar(self, chave):
        """Fecha a janela aberta; uma janela já fechada ou nunca aberta não é erro (R15).
        Closes the open window; a window already closed or never opened is not an error (R15)."""
        amb = self.amb
        janela = amb.d["janelas"].get(chave)
        if janela is None or janela["ident"] is None:
            return
        amb.adaptador.fechar(janela["ident"])
        janela["ident"] = None
        amb.evento("fechou", janela=chave, agente=janela["agente"])
        amb.salvar()

    def pedir_continuacao_por_erros(self, job, k, texto_dos_erros, assinatura):
        """Grava o arquivo de erros e deixa a linha que aponta para ele pendente.
        Writes the errors file and leaves the line pointing to it pending."""
        rodada = self.amb.rodada_do(job)
        janela = self.amb.d["janelas"][job["janela"]]
        escrita.gravar(Path(janela["worktree"]), mensagens.arquivo_de_erros(rodada, k), texto_dos_erros)
        job["linha"] = mensagens.linha_de_erros(rodada, k)
        job["invalida"] = assinatura
