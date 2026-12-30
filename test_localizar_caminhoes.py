import os
import unittest
from datetime import date, datetime
from unittest import mock

import localizar_caminhoes as lc
from sharepoint_client import ArquivoNaoEncontrado

HOJE = date(2026, 12, 29)
LOCAL = {"latitude": -7.19, "longitude": -48.2, "fixTime": "2026-12-29T17:05:00Z", "speed": 41.6,
         "ignition": True, "address": "Rua A;\nCentro", "valid": True}


def entregas(*linhas):
    """(dia, romaneio, placa, motorista, situacao da rota)"""
    return "\n".join(["DataRota;Romaneio;Placa;Motorista;SituacaoRota", *(";".join(l) for l in linhas)])


UMA = entregas(("2026-12-28", "R2", "ABC-1D23", "721", "Em andamento"))


class TestLocalizacao(unittest.TestCase):
    def test_junta_as_rotas_abertas_do_caminhao(self):
        rotas = lc.rotas_em_andamento([
            entregas(("2026-12-28", "R2", "ABC-1D23", "721", "Em andamento"), ("2026-12-28", "R2", "ABC-1D23", "721", "Em andamento"),
                     ("2026-12-28", "R3", "DEF-4G56", "722", "Finalizada"), ("2026-12-29", "R4", "ABC-1D23", "721", "Programada")),
            entregas(("2026-12-26", "R1", "ABC-1D23", "720", "Em andamento"))])
        self.assertEqual({p: [r["Romaneio"] for r in l] for p, l in rotas.items()}, {"ABC-1D23": ["R1", "R2"]})
        l, = lc.montar_linhas(rotas, {"ABC-1D23": LOCAL}, HOJE)
        self.assertEqual((l["DataRota"], l["Romaneio"], l["Motorista"]), ("2026-12-26 / 2026-12-28", "R1 / R2", "720 / 721"))

    def test_arquivo_ainda_sem_a_coluna_nao_para_o_registro(self):
        self.assertEqual(lc.rotas_em_andamento(["DataRota;Romaneio;Placa;Motorista\n2026-12-28;R1;ABC-1D23;1"]), {})

    def test_linha_na_hora_de_brasilia_e_veiculo_sem_rota_sai_sem_motorista(self):
        rotas = lc.rotas_em_andamento([UMA])
        linhas = lc.montar_linhas(rotas, {"ABC-1D23": LOCAL, "ZZZ-9Z99": LOCAL}, HOJE)
        self.assertEqual([(x["Placa"], x["DataRota"], x["Revenda"], x["Romaneio"], x["Motorista"]) for x in linhas],
                         [("ABC-1D23", "2026-12-28", "3674", "R2", "721"), ("ZZZ-9Z99", "", "", "", "")])
        self.assertEqual(len(lc.montar_linhas({}, {"ZZZ-9Z99": LOCAL}, HOJE)), 1)
        l = linhas[0]
        self.assertEqual((l["Romaneio"], l["Motorista"], l["PosicaoEm"], l["VelocidadeKmH"], l["Ignicao"]),
                         ("R2", "721", "2026-12-29 14:05:00", "42", "Ligada"))
        antiga = {**LOCAL, "fixTime": "2026-12-28T17:05:00Z"}
        self.assertEqual(lc.montar_linhas(rotas, {"ABC-1D23": antiga}, HOJE), [])

    def test_le_todas_as_paginas_e_descarta_posicao_invalida(self):
        cheia = [{"plate": "abc-1d23", "location": LOCAL}] * lc.POR_PAGINA
        resto = [{"plate": "DEF1G45", "location": {**LOCAL, "valid": False}}, {"plate": "GHI1J67", "location": None}]
        with mock.patch.object(lc, "_pagina", side_effect=[cheia, resto]) as p:
            self.assertEqual(list(lc.ler_posicoes("k")), ["ABC-1D23"])
        self.assertEqual([c.args[1] for c in p.call_args_list], [0, lc.POR_PAGINA])

    def test_nao_repete_posicao(self):
        rotas = lc.rotas_em_andamento([UMA])
        linhas = lc.montar_linhas(rotas, {"ABC-1D23": LOCAL}, HOJE)
        primeiro, n = lc.juntar(b"", linhas)
        self.assertEqual(n, 1)
        self.assertEqual(lc.juntar(primeiro, linhas), (primeiro, 0))

    def test_execucao_completa_e_log_sem_dados(self):
        gravados = {}

        def ler(token, biblioteca, caminho):
            if caminho == "3674/GERAL/ENTREGAS 122026.csv":
                return UMA.encode("utf-8-sig")
            raise ArquivoNaoEncontrado("x")
        ambiente = {"INFLEET_TOKEN": "segredo", "SP_LISTA_CONFIRMACOES": "b"}
        with mock.patch.dict(os.environ, ambiente), mock.patch.object(lc, "datetime", wraps=datetime) as d, \
                mock.patch.object(lc, "obter_token", return_value="t"), \
                mock.patch.object(lc, "_pagina", return_value=[{"plate": "ABC1D23", "location": LOCAL}]), \
                mock.patch.object(lc, "ler_da_biblioteca", side_effect=ler), \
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
