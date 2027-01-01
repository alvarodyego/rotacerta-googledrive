import csv
import io
import json
import unittest
from datetime import date, datetime
from unittest import mock

import enviar_confirmacoes as ec
from sharepoint_client import ArquivoNaoEncontrado
from test_pedidos_parser import CAB_CLI, CAB_PED, cliente, montar, pedido

DIA = date(2026, 12, 18)


class Agora(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 21, 12, tzinfo=tz)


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

    def test_lugar_do_cliente_vai_para_o_mapa_e_fica_vazio_sem_coordenada(self):
        cargas = montar(pedido("0001", "0001-0001"))
        carga = next(iter(cargas.values()))
        (linha,) = ec.linhas_do_dia(DIA, cargas, {})
        e = carga.entregas[0]
        self.assertEqual((linha["Latitude"], linha["Longitude"]), (e.latitude, e.longitude))
        carga.sem_coordenada, carga.entregas = carga.entregas, []
        (linha,) = ec.linhas_do_dia(DIA, cargas, {})
        self.assertEqual((linha["Latitude"], linha["Longitude"]), ("", ""))

    def test_troca_do_painel_vai_para_o_sharepoint(self):
        cargas = montar(pedido("0001", "0001-0001", rom="R3", placa="OLL3030"), pedido("0002", "0001-0002", rom="R4"))
        antes = ec.linhas_do_dia(DIA, cargas, {})
        depois = ec.linhas_do_dia(DIA, cargas, {}, None, {"R3": ["722", "DEF-4G56"], "R4": ["", ""]})
        self.assertEqual([(l["Motorista"], l["Placa"], l["EmRota"]) for l in depois],
                         [("722", "DEF-4G56", "Sim"), (antes[1]["Motorista"], antes[1]["Placa"], "Sim")])

    def test_entregue_em_lote_perde_para_o_acerto_e_nao_cita_o_motorista(self):
        def doc(codigo, rotulo):
            return {"updateTime": "x", "fields": {"data": {"stringValue": "2026-12-18"}, "codigo": {"stringValue": codigo},
                    "rotulo": {"stringValue": rotulo}, "status": {"stringValue": "entregue"},
                    "atualizado_em": {"timestampValue": "2027-01-01T09:45:42.7Z"}}}
        with mock.patch.object(ec, "_consultar_marcacoes", return_value=[
                doc("00010001", "ABC-1234 - Motorista 1 (carga inicial 01/01/2027)"), doc("00010002", "ABC-1234 - Motorista 1")]):
            marcas = ec.ler_marcacoes(DIA)
        cargas = montar(pedido("0001", "0001-0001"), pedido("0002", "0001-0001"), pedido("0003", "0001-0002"))
        acertos = {"202612180001": ("2026-12-20", "Devolução parcial"), "202612180003": ("2026-12-20", "Devolução")}
        self.assertEqual([(l["Situacao"], l["MarcadoEm"], l["Acerto"]) for l in ec.linhas_do_dia(DIA, cargas, marcas, acertos)], [
            ("Devolução parcial", "", "Devolução parcial"), ("Entregue", "", ""),
            ("Entregue", "2027-01-01T09:45:42Z", "Devolução")])

    def test_cliente_em_duas_cargas_tem_uma_marcacao_em_cada(self):
        cargas = montar(pedido("0001", "0001-0001", rom="R1"), pedido("0002", "0001-0001", rom="R2"))
        marcas = {"R2-00010001": ["Devolução", "x"]}
        self.assertEqual([l["Situacao"] for l in ec.linhas_do_dia(DIA, cargas, marcas)], [ec.SEM_MARCACAO, "Devolução"])
        marcas["00010001"] = ["Entregue", "x"]  # marcado antes de haver marcacao por carga
        self.assertEqual([l["Situacao"] for l in ec.linhas_do_dia(DIA, cargas, marcas)], ["Entregue", "Devolução"])

    def test_o_que_saiu_da_rota_no_painel_fica_fora_de_rota(self):
        cargas = montar(pedido("0001", "0001-0001", rom="R1"), pedido("0002", "0001-0002", rom="R1"),
                        pedido("0003", "0001-0001", rom="R2"))
        linhas = ec.linhas_do_dia(DIA, cargas, {}, None, {"R1": ["", "", "00010002"], "R2": ["", "", "*"]})
        self.assertEqual([(l["EmRota"], bool(l["SituacaoRota"])) for l in linhas],
                         [("Sim", True), ("Não", False), ("Não", False)])

    def test_situacao_da_rota(self):
        def sit(hoje, marcas, finalizadas=()):
            cargas = montar(pedido("0001", "0001-0001"), pedido("0002", "0001-0002"),
                            pedido("0003", "0001-0001", rom="R2", placa="CEV1234"))
            linhas = ec.linhas_do_dia(DIA, cargas, marcas, finalizadas=list(finalizadas), hoje=hoje)
            self.assertEqual([l["SituacaoRota"] for l in linhas if l["EmRota"] == "Não"], [""])
            return {l["SituacaoRota"] for l in linhas if l["EmRota"] == "Sim"}
        rom = self.linhas[0]["Romaneio"]
        um = {"00010001": ["Entregue", ""]}
        dia = lambda n: date(2026, 12, 18 + n)
        self.assertEqual(sit(dia(0), um), {"Programada"})
        self.assertEqual(sit(dia(1), um), {"Em andamento"})
        self.assertEqual(sit(dia(5), {**um, "00010002": ["Voltar depois / Fechado", ""]}), {"Em andamento"})
        self.assertEqual(sit(dia(6), um), {"Sem conclusão"})
        self.assertEqual(sit(dia(1), {**um, "00010002": ["Devolução", ""]}), {"Concluída"})
        self.assertEqual(sit(dia(1), {}, [rom]), {"Finalizada"})
        acerto = {l["Pedido"]: ("2026-12-20", "Entregue") for l in self.linhas}
        linhas = ec.linhas_do_dia(DIA, montar(pedido("0001", "0001-0001")), {}, acerto, hoje=dia(2))
        self.assertEqual(linhas[0]["SituacaoRota"], "Concluída")

    def test_rota_reaberta_volta_a_ficar_aberta(self):
        def doc(rota, **extra):
            return {"fields": {"data": {"stringValue": "2026-12-28"}, "rota": {"stringValue": rota}, **extra}}
        docs = [doc("R1"), doc("R2", reaberta_em={"timestampValue": "x"}), doc("R3", reaberta_em={"nullValue": None}), {}]
        with mock.patch.object(ec, "_consultar_marcacoes", return_value=docs):
            self.assertEqual(ec.ler_finalizadas([date(2026, 12, 28)]), {"2026-12-28": ["R1", "R3"]})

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
        bom = {"updateTime": "2026-12-28T12:00:00.5Z", "fields": {"data": {"stringValue": "2026-12-28"},
            "codigo": {"stringValue": "00010001"}, "status": {"stringValue": "entregue"}}}
        ruins = [{"updateTime": "x"}, {"updateTime": "x", "fields": {"status": {"stringValue": "entregue"}}},
                 {"updateTime": "x", "fields": {"codigo": {"integerValue": "1"}, "status": {"stringValue": "fechado"}}}]
        with mock.patch.object(ec, "_consultar_marcacoes", return_value=[*ruins, bom]):
            self.assertEqual(ec.ler_marcacoes(date(2026, 12, 28)), {"00010001": ["Entregue", "2026-12-28T12:00:00Z"]})

    def test_so_grava_quando_ha_novidade(self):
        gravados, marcas, ultima, trocas, fins, novas = {}, {}, ["a"], {}, {}, set()
        textos = {"PED": "\n".join([CAB_PED, pedido("0001", "0001-0001")]), "CLI": "\n".join([CAB_CLI, cliente(1)])}

        def ler(token, bib, caminho):
            if caminho not in gravados:
                raise ArquivoNaoEncontrado()
            return gravados[caminho]

        def rodar():
            with mock.patch("builtins.print") as p:
                ec.main()
            return p.call_args_list[0][0][0].removeprefix("Confirmacoes, Araguaína: ")

        with mock.patch.dict("os.environ", SP_LISTA_CONFIRMACOES="x"), mock.patch.multiple(
                ec, OUTRAS=(), obter_token=lambda: "t", consultar_ajustes=lambda d: [], ler_da_biblioteca=ler, ultima_marcacao=lambda: ultima[0],
                gravar_na_biblioteca=lambda t, b, c, d: gravados.__setitem__(c, d),
                consultar=lambda t, c: "v1", arquivos_de_pedidos=lambda h, d, r: ["PED"],
                baixar=lambda t, c: (textos["PED" if c == "PED" else "CLI"].encode("latin-1"), ""),
                ler_marcacoes=lambda d, r: dict(marcas), ler_trocas=lambda d, r, a: json.loads(json.dumps(trocas)),
                ler_finalizadas=lambda d, r: dict(fins),
                dias_com_novidade=lambda d: novas,
                contar_marcacoes=lambda d, r: len(marcas) if d == DIA else 0, datetime=Agora):
            self.assertIn("0 marcados, 0 com acerto, 2 arquivo(s)", rodar())
            self.assertEqual(rodar(), "nenhuma confirmacao nova.")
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
            self.assertEqual(rodar(), "nenhuma confirmacao nova.")
            # Finalizar a rota, sem mais nada novo, tambem regrava.
            fins[linha["DataRota"]] = [linha["Romaneio"]]
            self.assertIn("2 arquivo(s)", rodar())
            self.assertIn(";Finalizada", gravados["3674/GERAL/ENTREGAS 122026.csv"].decode("utf-8-sig"))
            # Trocar a marcacao nao muda a quantidade: quem acusa e' o horario.
            marcas["00010001"], ultima[0] = ["Entregue", "2026-12-21T12:00:00Z"], "c"
            novas.add(linha["DataRota"])
            self.assertIn("2 arquivo(s)", rodar())
            self.assertIn(";Entregue;2026-12-21T12:00:00Z;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
            # Desmarcar nao deixa horario: quem acusa e' a quantidade.
            marcas.clear()
            self.assertIn("2 arquivo(s)", rodar())
            self.assertIn(";Sem marcação;;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
            self.assertEqual(rodar(), "nenhuma confirmacao nova.")
            # Fora da janela relida, a troca guardada no controle continua valendo.
            trocas.clear()
            with mock.patch.object(ec, "DIAS_TROCA", 0):
                rodar()
            self.assertIn(";DEF-4G56;722;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))

    def test_cada_revenda_le_e_grava_so_o_dela(self):
        """O mesmo romaneio e o mesmo cliente nas tres: nada pode passar de uma para a outra."""
        gravados, perguntas = {}, []
        ped = "\n".join([CAB_PED, pedido("0001", "0001-0001")])
        cli = "\n".join([CAB_CLI, cliente(1)])

        def banco(consulta, colecao=ec.FIRESTORE_COLECAO_STATUS):
            perguntas.append(json.dumps(consulta))
            if "orderBy" in consulta:
                return []
            docs = [{"updateTime": "2026-12-19T12:00:00Z", "fields": {
                "data": {"stringValue": "2026-12-18_3675"}, "codigo": {"stringValue": "00010001"},
                "status": {"stringValue": "entregue"}}}]
            return docs if "2026-12-18_3675" in perguntas[-1] and colecao == ec.FIRESTORE_COLECAO_STATUS else []

        def ler(token, bib, caminho):
            if caminho not in gravados:
                raise ArquivoNaoEncontrado()
            return gravados[caminho]

        def baixar(token, caminho):
            if "2737" in caminho and "PEDIDOS" in caminho:
                raise ec.SharePointError("fora do ar")
            return (ped if "PEDIDOS" in caminho else cli).encode("latin-1"), ""

        ajuste = [{"fields": {"data": {"stringValue": "2026-12-18_3675"}, "rota_id": {"stringValue": "000000001"},
                              "motorista_numero": {"stringValue": "781"}}}]
        with mock.patch.dict("os.environ", SP_LISTA_CONFIRMACOES="x"), mock.patch("builtins.print") as p, mock.patch.multiple(
                ec, obter_token=lambda: "t", consultar_ajustes=lambda d: ajuste, ler_da_biblioteca=ler,
                gravar_na_biblioteca=lambda t, b, c, d: gravados.__setitem__(c, d), consultar=lambda t, c: "v1",
                baixar=baixar, _consultar_marcacoes=banco, contar_marcacoes=lambda d, r: 0, datetime=Agora):
            ec.main()
        self.assertEqual(set(gravados), {f"{r}/{v}/ENTREGAS 122026.csv" for r in ("3674", "3675") for v in ("GERAL", "101")}
                         | {"controle-do-robo.json", "controle-do-robo 3675.json"})
        self.assertIn(";3674;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
        self.assertIn(";Sem marcação;", gravados["3674/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
        self.assertIn(";Entregue;", gravados["3675/101/ENTREGAS 122026.csv"].decode("utf-8-sig"))
        self.assertIn("::warning::Confirmacoes de Araguatins nao gravadas: fora do ar", [c[0][0] for c in p.call_args_list])


if __name__ == "__main__":
    unittest.main()
