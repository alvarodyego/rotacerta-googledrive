import csv
import io
import json
import unittest
from datetime import date
from unittest import mock

import enviar_confirmacoes as ec
from sharepoint_client import ArquivoNaoEncontrado
from test_pedidos_parser import CAB_CLI, CAB_PED, cliente, montar, pedido

DIA = date(2026, 12, 18)


def pedido_de(vendedor, *args, **kw):
    return pedido(*args, **kw).replace(";101;", f";{vendedor};")


class TestLinhas(unittest.TestCase):
    def setUp(self):
        cargas = montar(pedido("0001", "0001-0001"), pedido("0002", "0001-0001", nf="000000011"),
                        pedido_de("0102", "0003", "0001-0002"))
        self.linhas = ec.linhas_do_dia(DIA, cargas, {"00010001": ["Entregue", "2026-12-19T12:00:00Z"]})

    def test_marcacao_vale_para_todos_os_pedidos_do_cliente(self):
        self.assertEqual([(l["Pedido"], l["NotaFiscal"], l["Situacao"]) for l in self.linhas], [
            ("202612180001", "10", "Entregue"), ("202612180002", "11", "Entregue"),
            ("202612180003", "10", ec.SEM_MARCACAO)])

    def test_em_rota_segue_a_regra_das_placas(self):
        cargas = montar(pedido("0001", "0001-0001"), pedido("0002", "0001-0001", rom="R2", placa="CEV1234"),
                        pedido("0003", "0001-0001", rom="R3", placa="OLL3030"),
                        pedido("0004", "0001-0002", rom="R3", placa="OLL3030", ocorr="059"))
        self.assertEqual({l["Pedido"][-4:]: l["EmRota"] for l in ec.linhas_do_dia(DIA, cargas, {})},
                         {"0001": "Sim", "0002": "Não", "0003": "Sim", "0004": "Não"})

    def test_troca_do_painel_vai_para_o_sharepoint(self):
        cargas = montar(pedido("0001", "0001-0001", rom="R3", placa="OLL3030"), pedido("0002", "0001-0002", rom="R4"))
        antes = ec.linhas_do_dia(DIA, cargas, {})
        depois = ec.linhas_do_dia(DIA, cargas, {}, None, {"R3": ["722", "DEF-4G56"], "R4": ["", ""]})
        self.assertEqual([(l["Motorista"], l["Placa"], l["EmRota"]) for l in depois],
                         [("722", "DEF-4G56", "Sim"), (antes[1]["Motorista"], antes[1]["Placa"], "Sim")])

    def test_vendedor_so_recebe_os_pedidos_dele(self):
        arquivos = {c: [l["Vendedor"] for l in csv.DictReader(io.StringIO(b.decode("utf-8-sig")), delimiter=";")]
                    for c, b in ec.montar_arquivos(self.linhas).items()}
        self.assertEqual(arquivos, {
            "3674/GERAL/ENTREGAS 122026.csv": ["101", "101", "102"],
            "3674/101/ENTREGAS 122026.csv": ["101", "101"],
            "3674/102/ENTREGAS 122026.csv": ["102"]})


class TestExecucao(unittest.TestCase):
    """SharePoint e Firestore de mentira, na memoria."""

    def test_registro_fora_do_padrao_nao_para_o_envio(self):
        bom = {"updateTime": "2026-12-28T12:00:00.5Z", "fields": {
            "codigo": {"stringValue": "00010001"}, "status": {"stringValue": "entregue"}}}
        ruins = [{"updateTime": "x"}, {"updateTime": "x", "fields": {"status": {"stringValue": "entregue"}}},
                 {"updateTime": "x", "fields": {"codigo": {"integerValue": "1"}, "status": {"stringValue": "fechado"}}}]
        with mock.patch.object(ec, "_consultar_marcacoes", return_value=[*ruins, bom]):
            self.assertEqual(ec.ler_marcacoes(date(2026, 12, 28)), {"00010001": ["Entregue", "2026-12-28T12:00:00Z"]})

    def test_so_grava_quando_ha_novidade(self):
        gravados, marcas, ultima, trocas = {}, {}, ["a"], {}
        textos = {"PED": "\n".join([CAB_PED, pedido("0001", "0001-0001")]), "CLI": "\n".join([CAB_CLI, cliente(1)])}

        def ler(token, bib, caminho):
            if caminho not in gravados:
                raise ArquivoNaoEncontrado()
            return gravados[caminho]

        def rodar():
            with mock.patch("builtins.print") as p:
                ec.main()
            return p.call_args[0][0]

        with mock.patch.dict("os.environ", SP_LISTA_CONFIRMACOES="x"), mock.patch.multiple(
                ec, obter_token=lambda: "t", ler_da_biblioteca=ler, ultima_marcacao=lambda: ultima[0],
                gravar_na_biblioteca=lambda t, b, c, d: gravados.__setitem__(c, d),
                consultar=lambda t, c: "v1", arquivos_de_pedidos=lambda h, d: ["PED"],
                baixar=lambda t, c: (textos["PED" if c == "PED" else "CLI"].encode("latin-1"), ""),
                ler_marcacoes=lambda d: dict(marcas), ler_trocas=lambda d: json.loads(json.dumps(trocas)), DIAS_RECENTES=36500, DIAS_CONFERENCIA=36500):
            self.assertIn("0 marcados, 0 com acerto, 2 arquivo(s)", rodar())
            self.assertEqual(rodar(), "Nenhuma confirmacao nova.")
            marcas["00010001"], ultima[0] = ["Devolução", "2026-12-19T12:00:00Z"], "b"
            self.assertIn("1 marcados, 0 com acerto, 2 arquivo(s)", rodar())
            self.assertIn("Devolução", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
            self.assertEqual(json.loads(gravados[ec.CONTROLE])["ultima"], "b")
            # Trocar no painel, sem arquivo nem marcacao nova, ja' regrava.
            linha = next(csv.DictReader(io.StringIO(gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig")), delimiter=";"))
            trocas[linha["DataRota"]] = {linha["Romaneio"]: ["722", "DEF-4G56"]}
            self.assertIn("2 arquivo(s)", rodar())
            for pasta in ("101", "GERAL"):
                self.assertIn(";DEF-4G56;722;", gravados[f"3674/{pasta}/ENTREGAS 122026.csv"].decode("utf-8-sig"))
            self.assertEqual(rodar(), "Nenhuma confirmacao nova.")
            # Fora da janela relida, a troca guardada no controle continua valendo.
            trocas.clear()
            with mock.patch.object(ec, "DIAS_TROCA", 0):
                rodar()
            self.assertIn(";DEF-4G56;722;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
