"""O relógio de verdade (briefing 2d-5a, seção 1.5).
The real clock (briefing 2d-5a, section 1.5).
"""
import time


class RelogioDoSistema:
    """`agora` é `time.time()`, e não `time.monotonic()`, de propósito: `vista.desde` e
    `janela.momento` ficam no estado em disco e precisam valer depois de uma queda ou de um
    reinício; o relógio monotônico conta desde o boot e não sobrevive a isso.
    `agora` is `time.time()`, not `time.monotonic()`, on purpose: `vista.desde` and `janela.momento`
    are kept in the on-disk state and must stay valid after a crash or a restart; the monotonic
    clock counts from boot and does not survive that."""

    def agora(self):
        return time.time()

    def dormir(self, segundos):
        time.sleep(max(0, segundos))
