import os
import unittest
from datetime import date, datetime
from unittest import mock

import localizar_caminhoes as lc
from pedidos_parser import COLUNAS_PEDIDOS
from sharepoint_client import ArquivoNaoEncontrado

HOJE = date(2026, 12, 29)
LOCAL = {"latitude": -7.19, "longitude": -48.2, "fixTime": "2026-12-29T17:05:00Z", "speed": 41.6,
         "ignition": True, "address": "Rua A;\nCentro", "valid": True}


def pedidos(*linhas):
    """(romaneio, placa, motorista, data)"""
    corpo = [";".join(("1", r, "0001-0001", "101", p, m, "", d, "9", "001")) for r, p, m, d in linhas]
    return "\n".join([";".join(COLUNAS_PEDIDOS), *corpo])


class TestLocalizacao(unittest.TestCase):
    def test_vale_a_carga_do_ultimo_dia_antes_de_hoje(self):
        texto = pedidos(("R1", "ABC1D23", "0720", "27/12/2026"), ("R2", "ABC1D23", "0721", "28/12/2026"),
                        ("R3", "ABC1D23", "0722", "29/12/2026"), ("R4", "XXX4444", "0723", "28/12/2026"))
        dia, cargas = lc.rota_em_andamento([texto], HOJE)
        self.assertEqual(dia, date(2026, 12, 28))
        self.assertEqual({p: [c.romaneio for c in l] for p, l in cargas.items()}, {"ABC-1D23": ["R2"]})

    def test_troca_do_painel_segue_o_caminhao_de_verdade(self):
        texto = pedidos(("R1", "OLL3030", "0799", "28/12/2026"), ("R2", "ABC1D23", "0721", "28/12/2026"))
        _, cargas = lc.rota_em_andamento([texto], HOJE, {"2026-12-28": {"R1": ["722", "DEF-4G56"]}, "2026-12-27": {"R2": ["9", ""]}})
        self.assertEqual({p: [(c.romaneio, c.motorista) for c in l] for p, l in cargas.items()},
                         {"DEF-4G56": [("R1", "722")], "ABC-1D23": [("R2", "721")]})

    def test_rota_velha_nao_vale(self):
        self.assertEqual(lc.rota_em_andamento([pedidos(("R1", "ABC1D23", "1", "20/12/2026"))], HOJE), (None, {}))

    def test_linha_na_hora_de_brasilia_e_veiculo_sem_rota_sai_sem_motorista(self):
        dia, cargas = lc.rota_em_andamento([pedidos(("R2", "ABC1D23", "0721", "28/12/2026"))], HOJE)
        linhas = lc.montar_linhas(dia, cargas, {"ABC-1D23": LOCAL, "ZZZ-9Z99": LOCAL}, HOJE)
        self.assertEqual([(x["Placa"], x["DataRota"], x["Revenda"], x["Romaneio"], x["Motorista"]) for x in linhas],
                         [("ABC-1D23", "2026-12-28", "3674", "R2", "721"), ("ZZZ-9Z99", "", "", "", "")])
        self.assertEqual(len(lc.montar_linhas(None, {}, {"ZZZ-9Z99": LOCAL}, HOJE)), 1)
        l = linhas[0]
        self.assertEqual((l["Romaneio"], l["Motorista"], l["PosicaoEm"], l["VelocidadeKmH"], l["Ignicao"]),
                         ("R2", "721", "2026-12-29 14:05:00", "42", "Ligada"))
        antiga = {**LOCAL, "fixTime": "2026-12-28T17:05:00Z"}
        self.assertEqual(lc.montar_linhas(dia, cargas, {"ABC-1D23": antiga}, HOJE), [])

    def test_le_todas_as_paginas_e_descarta_posicao_invalida(self):
        cheia = [{"plate": "abc-1d23", "location": LOCAL}] * lc.POR_PAGINA
        resto = [{"plate": "DEF1G45", "location": {**LOCAL, "valid": False}}, {"plate": "GHI1J67", "location": None}]
        with mock.patch.object(lc, "_pagina", side_effect=[cheia, resto]) as p:
            self.assertEqual(list(lc.ler_posicoes("k")), ["ABC-1D23"])
        self.assertEqual([c.args[1] for c in p.call_args_list], [0, lc.POR_PAGINA])

    def test_nao_repete_posicao(self):
        dia, cargas = lc.rota_em_andamento([pedidos(("R2", "ABC1D23", "0721", "28/12/2026"))], HOJE)
        linhas = lc.montar_linhas(dia, cargas, {"ABC-1D23": LOCAL}, HOJE)
        primeiro, n = lc.juntar(b"", linhas)
        self.assertEqual(n, 1)
        self.assertEqual(lc.juntar(primeiro, linhas), (primeiro, 0))

    def test_execucao_completa_e_log_sem_dados(self):
        gravados = {}
        ambiente = {"INFLEET_TOKEN": "segredo", "SP_LISTA_CONFIRMACOES": "b"}
        with mock.patch.dict(os.environ, ambiente), mock.patch.object(lc, "datetime", wraps=datetime) as d, \
                mock.patch.object(lc, "obter_token", return_value="t"), \
                mock.patch.object(lc, "ler_trocas", return_value={}), \
                mock.patch.object(lc, "baixar", return_value=(pedidos(("R2", "ABC1D23", "0721", "28/12/2026")).encode(), "")), \
                mock.patch.object(lc, "_pagina", return_value=[{"plate": "ABC1D23", "location": LOCAL}]), \
                mock.patch.object(lc, "ler_da_biblioteca", side_effect=ArquivoNaoEncontrado("x")), \
                mock.patch.object(lc, "gravar_na_biblioteca", side_effect=lambda t, b, c, x: gravados.update({c: x})), \
                mock.patch("builtins.print") as p:
            d.now.return_value = datetime(2026, 12, 29, 14, 10, tzinfo=lc.BRASILIA)
            lc.main()
        self.assertEqual(list(gravados), ["3674/GERAL/LOCALIZACAO/122026/POSICOES 2026-12-29.csv"])
        self.assertEqual(p.call_args.args[0], "Localizacao: 1 caminhoes em rota, 1 veiculos com posicao de hoje, 1 nova(s)")

    def test_sem_chave_fica_desligado(self):
        with mock.patch.dict(os.environ, {"INFLEET_TOKEN": ""}), mock.patch.object(lc, "obter_token") as t:
            lc.main()
        t.assert_not_called()


if __name__ == "__main__":
    unittest.main()
