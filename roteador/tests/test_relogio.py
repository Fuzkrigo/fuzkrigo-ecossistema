"""Testes do relógio de verdade (briefing 2d-5a, seção 1.5).
Tests for the real clock (briefing 2d-5a, section 1.5).
"""
import time
import unittest
from unittest import mock

from roteador.relogio import RelogioDoSistema


class RelogioReal(unittest.TestCase):
    def test_agora_fica_a_menos_de_5_s_de_time_time(self):
        self.assertLess(abs(RelogioDoSistema().agora() - time.time()), 5)

    def test_agora_nao_e_monotonico_e_vale_depois_de_um_reinicio(self):
        """`time.monotonic()` conta desde o boot e não serve para `vista.desde` e `janela.momento`.
        `time.monotonic()` counts from boot and does not suit `vista.desde` and `janela.momento`."""
        self.assertGreater(RelogioDoSistema().agora(), 1_000_000_000)

    def test_dormir_chama_time_sleep(self):
        with mock.patch("roteador.relogio.time.sleep") as sono:
            RelogioDoSistema().dormir(2.5)
        sono.assert_called_once_with(2.5)

    def test_dormir_com_negativo_nao_levanta_erro_e_dorme_zero(self):
        with mock.patch("roteador.relogio.time.sleep") as sono:
            RelogioDoSistema().dormir(-1)
        sono.assert_called_once_with(0)
        RelogioDoSistema().dormir(-1)

    def test_dormir_de_verdade_espera_o_tempo_pedido(self):
        antes = time.monotonic()
        RelogioDoSistema().dormir(0.05)
        self.assertGreaterEqual(time.monotonic() - antes, 0.04)


if __name__ == "__main__":
    unittest.main()
