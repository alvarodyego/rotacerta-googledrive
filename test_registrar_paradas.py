import base64
import io
import json
import os
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import registrar_paradas as rp
from relatorio_motoristas import LOCAL_JUNTO, LOCAL_NAO, LOCAL_SEM, LOCAL_SIM, clientes_das_rotas, conferir_placas
from sharepoint_client import ArquivoNaoEncontrado, SharePointError

DIA = date(2026, 12, 30)
BASE = (-7.2270, -48.2490)
BAR = (-7.1900, -48.2000)      # cliente 1
VIZINHO = (-7.1905, -48.2000)  # cliente 2, a 56 m do 1
POSTO = (-7.2100, -48.2200)    # longe de todos
GERAL = "3674/GERAL/LOCALIZACAO"


def p(hora, lugar, vel=0):
    h, m = map(int, hora.split(":"))
    return rp.Ponto(datetime(2026, 12, 30, h, m, tzinfo=rp.BRASILIA), *lugar, vel, "Rua do rastreador")


def entrega(codigo, lugar, rota="2026-12-29", romaneio="R1", motorista="721", situacao="Entregue", placa="ABC-1D23",
            da_rota="Em andamento"):
    return {"DataRota": rota, "Romaneio": romaneio, "Placa": placa, "Motorista": motorista, "CodigoCliente": codigo,
            "Cliente": f"CLIENTE {codigo}", "Pedido": "P" + codigo, "Situacao": situacao, "EmRota": "Sim",
            "SituacaoRota": da_rota, "Latitude": str(lugar[0]), "Longitude": str(lugar[1])}


def no_meio(*pontos):
    """Entre a saida e a volta 'a base, para nada ser a ponta do dia."""
    return [p("06:00", BASE), p("06:30", BASE, 40), *pontos, p("20:00", BASE, 40), p("20:10", BASE)]


def linhas(pontos, entregas, hoje=date(2026, 12, 31)):
    return rp.montar_linhas(DIA, "ABC-1D23", pontos, entregas, {"1": "RUA UM 10"}, BASE, "Histórico", hoje)


class TestParadas(unittest.TestCase):
    def test_tempo_no_cliente(self):
        r = linhas(no_meio(p("08:00", BAR, 30), p("08:01", BAR), p("08:10", BAR), p("08:20", BAR), p("08:21", BAR, 20)),
                   [entrega("1", BAR), entrega("2", VIZINHO)])
        c, = [l for l in r if l["Tipo"] == rp.CLIENTE]
        self.assertEqual((c["CodigoCliente"], c["Cliente"], c["Endereco"], c["ClientesJunto"]), ("1", "CLIENTE 1", "RUA UM 10", "2"))
        self.assertEqual((c["Chegada"], c["Saida"], c["Minutos"], c["MargemMin"]), ("08:00", "08:20", "20", "1"))

    def test_passagem_e_semaforo_nao_contam(self):
        r = linhas(no_meio(p("08:00", BAR, 30), p("08:01", BAR), p("08:02", BAR, 30), p("09:00", POSTO, 30), p("09:01", POSTO),
                           p("09:06", POSTO), p("09:07", POSTO, 30)), [entrega("1", BAR)])
        self.assertEqual({l["Tipo"] for l in r}, {rp.PONTA})

    def test_manobra_nao_corta_a_parada(self):
        r = linhas(no_meio(p("08:00", BAR, 30), p("08:01", BAR), p("08:10", BAR), p("08:11", BAR, 8), p("08:12", BAR),
                           p("08:20", BAR), p("08:21", BAR, 20)), [entrega("1", BAR)])
        self.assertEqual([l["Minutos"] for l in r if l["Tipo"] == rp.CLIENTE], ["20"])

    def test_parado_fora_e_a_noite(self):
        r = linhas(no_meio(p("12:00", POSTO, 30), p("12:01", POSTO), p("12:50", POSTO), p("12:51", POSTO, 30)), [entrega("1", BAR)])
        self.assertEqual([l["Tipo"] for l in r], [rp.PONTA, rp.FORA, rp.PONTA])
        self.assertEqual((r[1]["CodigoCliente"], r[1]["Endereco"], r[1]["Motorista"]), ("", "Rua do rastreador", "721"))

    def test_noite_cortada_ao_lado_de_um_cliente_nao_e_entrega(self):
        noite = [p("00:10", BAR), p("02:40", BAR), p("02:45", BAR, 20), p("02:55", BAR), p("07:50", BAR), p("07:55", BAR, 30)]
        fim = [p("18:00", BAR, 30), p("18:10", BAR), p("19:00", BAR), p("19:10", BAR, 20), p("19:20", BAR), p("23:50", BAR)]
        r = linhas(noite + [p("12:00", POSTO), p("12:50", POSTO)] + fim, [entrega("1", BAR)])
        self.assertEqual([l["Tipo"] for l in r], [rp.PONTA, rp.PONTA, rp.FORA, rp.PONTA, rp.PONTA])

    def test_saida_de_madrugada_nao_e_entrega(self):
        r = linhas([p("00:10", BAR), p("02:20", BAR), p("02:22", POSTO, 30), p("02:24", POSTO), p("02:46", POSTO), p("02:48", BAR, 30),
                    p("02:50", BAR), p("07:59", BAR), p("08:00", BAR, 30), p("20:00", BASE)], [entrega("1", BAR)])
        self.assertEqual({l["Tipo"] for l in r}, {rp.PONTA})

    def test_duas_cargas_no_caminhao_nao_misturam_motoristas(self):
        longe = (-7.1500, -48.1500)
        r = linhas(no_meio(p("07:00", POSTO, 30), p("07:01", POSTO), p("07:20", POSTO), p("07:21", POSTO, 30),
                           p("08:00", BAR, 30), p("08:01", BAR), p("08:20", BAR), p("08:21", BAR, 30),
                           p("09:00", longe, 30), p("09:01", longe), p("09:20", longe), p("09:21", longe, 30),
                           p("12:00", POSTO, 30), p("12:01", POSTO), p("12:50", POSTO), p("12:51", POSTO, 30)),
                   [entrega("1", BAR, motorista="723"), entrega("3", longe, romaneio="R2", motorista="724")])
        self.assertEqual([(l["Tipo"], l["Romaneio"], l["Motorista"]) for l in r if l["Tipo"] in (rp.CLIENTE, rp.FORA)],
                         [(rp.FORA, "R1", "723"), (rp.CLIENTE, "R1", "723"), (rp.CLIENTE, "R2", "724"), (rp.FORA, "R2", "724")])

    def test_placa_trocada_aparece_para_conferir(self):
        lugares = [(-7.1 - n / 100, -48.2) for n in range(6)]
        entregas = [entrega(str(n), x) for n, x in enumerate(lugares)]
        def parou(placa, *onde, dia="2026-12-30"):
            return [{"Tipo": rp.FORA, "Placa": placa, "Data": dia, "Latitude": str(a), "Longitude": str(b)} for a, b in onde]
        conferir = lambda *ps: [(c["Romaneio"], c["Parou"], c["Outra"], c["OutraParou"]) for c in conferir_placas(
            entregas, sum(ps, []), date(2026, 12, 29))]
        certa, outra = parou("ABC-1D23", lugares[0]), parou("DEF-4G56", *lugares[1:5])
        self.assertEqual(conferir(certa, outra), [("R1", 1, "DEF-4G56", 4)])
        self.assertEqual(conferir(parou("ABC-1D23", *lugares), outra), [])
        self.assertEqual(conferir(certa, parou("DEF-4G56", *lugares, dia="2026-12-29")), [])  # antes de a carga sair
        self.assertEqual(conferir(outra), [])  # sem rastreador na placa dos Pedidos, nao ha' o que comparar

    def test_intervalo_longo_sem_leitura_vira_margem(self):
        r = linhas(no_meio(p("08:00", POSTO, 30), p("08:30", BAR), p("09:30", POSTO, 30)), [entrega("1", BAR)])
        c, = [l for l in r if l["Tipo"] == rp.CLIENTE]
        self.assertEqual((c["Minutos"], c["MargemMin"]), ("10", "80"))

    def test_parada_de_hoje_ainda_aberta(self):
        no_bar = [p("06:00", BASE), p("06:30", BASE, 40), p("08:01", BAR), p("08:10", BAR)]
        c, = [l for l in linhas(no_bar, [entrega("1", BAR)], hoje=DIA) if l["Tipo"] != rp.PONTA]
        self.assertIn("Ainda parado", c["Observacao"])
        no_posto = no_bar[:2] + [p("08:01", POSTO), p("08:40", POSTO)]
        self.assertEqual({l["Tipo"] for l in linhas(no_posto, [entrega("1", BAR)], hoje=DIA)}, {rp.PONTA})

    def test_mesmo_cliente_em_duas_rotas_fica_na_mais_nova(self):
        velha, nova = entrega("1", BAR, "2026-12-27", "R0", "720"), entrega("1", BAR)
        r = linhas(no_meio(p("08:00", BAR), p("08:10", BAR), p("08:11", BAR, 30)), [nova, velha])
        c, = [l for l in r if l["Tipo"] == rp.CLIENTE]
        self.assertEqual((c["Romaneio"], c["Motorista"]), ("R1", "721"))


class TestRelatorio(unittest.TestCase):
    def test_parada_no_local(self):
        r = linhas(no_meio(p("08:00", BAR), p("08:10", BAR), p("08:11", BAR, 30)), [entrega("1", BAR), entrega("2", VIZINHO)])
        entregas = [entrega("1", BAR), entrega("2", VIZINHO), entrega("3", POSTO), entrega("4", POSTO, placa="OLL-3030"),
                    entrega("1", BAR, "2026-12-29", "R9"), entrega("5", BAR, "2026-12-26"), entrega("6", BAR, da_rota="Programada")]
        c = {(l["CodigoCliente"], l["Romaneio"]): (l["Local"], l["Minutos"]) for l in clientes_das_rotas(entregas, r, date(2026, 12, 29))}
        self.assertEqual(c, {("1", "R1"): (LOCAL_SIM, 16), ("2", "R1"): (LOCAL_JUNTO, None), ("3", "R1"): (LOCAL_NAO, None),
                             ("4", "R1"): (LOCAL_SEM, None), ("1", "R9"): (LOCAL_JUNTO, None)})

    def test_cliente_com_pedido_pendente_nao_conta_como_entregue(self):
        pedidos = [entrega("1", BAR), {**entrega("1", BAR, situacao="Sem marcação"), "Pedido": "X"}]
        c, = clientes_das_rotas(pedidos, [], date(2026, 12, 29))
        self.assertEqual((c["Situacao"], c["pedidos"]), ("Sem marcação", ["P1", "X"]))


class TestExecucao(unittest.TestCase):
    """SharePoint e rastreador de mentira, em memoria."""

    def setUp(self):
        cab = "DataRota;Romaneio;Placa;Motorista;PosicaoEm;Latitude;Longitude;VelocidadeKmH;Endereco\n"
        e = entrega("1", BAR)
        self.arquivos = {
            f"{GERAL}/122026/POSICOES 2026-12-30.csv": (cab + "2026-12-29;R1;ABC-1D23;721;2026-12-30 08:05:00;-7.19;-48.2;0;Rua A").encode("utf-8-sig"),
            "3674/GERAL/ENTREGAS 122026.csv": (";".join(e) + "\n" + ";".join(e.values())).encode("utf-8-sig")}
        self.erro_ao_gravar = self.erro_no_painel = None
        self.no_painel = {}
        self.historico = [{"latitude": a.lat, "longitude": a.lon, "speed": a.velocidade, "valid": True, "address": "Rua A",
                           "fixTime": a.quando.astimezone(timezone.utc).isoformat()}
                          for a in no_meio(p("08:00", BAR, 30), p("08:01", BAR), p("08:20", BAR), p("08:21", BAR, 20))]

    def rodar(self, agora, historico="ok"):
        def ler(t, b, caminho):
            if caminho not in self.arquivos:
                raise ArquivoNaoEncontrado("x")
            return self.arquivos[caminho]

        def gravar(t, b, caminho, conteudo):
            if self.erro_ao_gravar and caminho.endswith(".xlsx"):
                raise SharePointError(self.erro_ao_gravar)
            self.arquivos[caminho] = conteudo

        def ao_painel(req, etapa):
            if self.erro_no_painel:
                raise SharePointError(self.erro_no_painel)
            corpo = json.loads(req.data)
            self.assertEqual(corpo["github"], "identidade")
            self.no_painel[corpo["mes"]] = base64.b64decode(corpo["arquivo"])
            return b"{}"

        def infleet(chave, consulta, variaveis):
            if consulta == rp.VEICULOS:
                return {"listVehicles": [{"id": "9", "plate": "ABC1D23"}]}
            self.chamadas = getattr(self, "chamadas", 0) + 1
            if historico == "falha" or (historico == "uma" and self.chamadas == 1):
                raise rp.InfleetError("HTTP 500")
            self.assertEqual(variaveis["id"], "9")
            self.assertGreaterEqual(variaveis["de"], "2026-12-30T03:00:00Z")
            self.assertLessEqual(variaveis["ate"], "2026-12-31T03:00:00Z")
            achados = [x for x in self.historico if variaveis["de"] <= x["fixTime"][:19] + "Z" < variaveis["ate"]]
            return {"listVehiclePositions": achados[-6:] if historico == "cortado" else achados}
        ambiente = {"INFLEET_TOKEN": "segredo", "SP_LISTA_CONFIRMACOES": "b", "ORIGEM_LAT": str(BASE[0]), "ORIGEM_LON": str(BASE[1])}
        cliente = mock.Mock(codigo="1", endereco="RUA UM 10")
        with mock.patch.dict(os.environ, ambiente), mock.patch.object(rp, "datetime", wraps=datetime) as d, \
                mock.patch.object(rp, "obter_token", return_value="t"), mock.patch.object(rp, "baixar", return_value=(b"", "")), \
                mock.patch.object(rp, "ler_clientes", return_value={"1": cliente}), \
                mock.patch.object(rp, "consultar_infleet", side_effect=infleet), \
                mock.patch.object(rp, "ler_da_biblioteca", side_effect=ler), \
                mock.patch.object(rp, "identidade_do_github", return_value="identidade"), \
                mock.patch.object(rp, "_abrir", side_effect=ao_painel), \
                mock.patch.object(rp, "gravar_na_biblioteca", side_effect=gravar), mock.patch("builtins.print") as imprime:
            d.now.return_value = agora
            rp.main()
        return " ".join(str(c.args[0]) for c in imprime.call_args_list)

    def controle(self):
        return json.loads(self.arquivos[f"{GERAL}/PARADAS/controle.json"])

    def paradas(self):
        return rp.ler_csv(self.arquivos[f"{GERAL}/PARADAS/PARADAS 122026.csv"])

    def test_grava_fecha_o_dia_e_nao_repete(self):
        agora = datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA)
        log = self.rodar(agora)
        self.assertEqual([l["Minutos"] for l in self.paradas() if l["Tipo"] == rp.CLIENTE], ["20"])
        self.assertEqual(self.controle()["fechados"], ["2026-12-30"])
        for dado in ("CLIENTE", "RUA", "-7.19", "ABC", "721"):
            self.assertNotIn(dado, log)
        antes = dict(self.arquivos)
        self.assertIn("ja' atualizado", self.rodar(agora + timedelta(minutes=10)))
        self.assertEqual(self.arquivos, antes)
        linhas_antes = self.paradas()
        self.rodar(agora + timedelta(hours=1))
        self.assertEqual(self.paradas(), linhas_antes)

    def test_historico_fora_do_ar_usa_as_posicoes_e_tenta_de_novo(self):
        agora = datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA)
        self.assertIn("1 completados pelas posicoes de 10 em 10 min", self.rodar(agora, "falha"))
        self.assertEqual(self.controle()["fechados"], [])
        self.rodar(agora + timedelta(hours=1))
        self.assertEqual({l["Fonte"] for l in self.paradas()}, {"Histórico do rastreador"})

    def test_falha_passageira_do_historico_e_calculo_novo_refaz_o_dia(self):
        agora = datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA)
        self.assertIn("0 completados pelas posicoes de 10 em 10 min, 1 falha(s)", self.rodar(agora, "uma"))
        with mock.patch.object(rp, "VERSAO", 99):
            self.assertIn("1 caminhoes", self.rodar(agora + timedelta(minutes=10)))
        self.assertEqual(self.controle()["versao"], 99)

    def test_dia_cortado_e_lido_aos_pedacos(self):
        self.arquivos[f"{GERAL}/122026/POSICOES 2026-12-30.csv"] += b"\r\n2026-12-29;R1;ABC-1D23;721;2026-12-30 06:10:00;-7.227;-48.249;0;Rua A"
        self.assertIn("0 completados pelas posicoes", self.rodar(datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA), "cortado"))
        self.assertEqual({l["Fonte"] for l in self.paradas()}, {"Histórico do rastreador"})

    def test_buraco_no_historico_e_tapado_pelas_posicoes(self):
        self.arquivos[f"{GERAL}/122026/POSICOES 2026-12-30.csv"] += b"\r\n2026-12-29;R1;ABC-1D23;721;2026-12-30 21:30:00;-7.227;-48.249;0;Rua A"
        self.rodar(datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA))
        self.assertEqual([(l["Minutos"], l["Fonte"]) for l in self.paradas() if l["Tipo"] == rp.CLIENTE],
                         [("20", "Histórico e posições de 10 em 10 min")])
        self.assertEqual(self.paradas()[-1]["Saida"], "21:30")

    def test_historico_com_poucas_leituras_a_menos_vale(self):
        cheio = [p(f"{h:02}:00", BAR) for h in range(6, 16)]
        self.assertTrue(rp.esta_completo(cheio[:4] + cheio[5:], cheio))
        self.assertFalse(rp.esta_completo(cheio[:5], cheio))
        self.assertFalse(rp.esta_completo([], cheio))

    def test_relatorio_aberto_por_alguem_nao_perde_as_paradas(self):
        self.erro_ao_gravar = "Gravar na biblioteca: HTTP 423 resourceLocked"
        self.rodar(datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA))
        self.assertTrue(self.paradas())
        self.assertEqual(self.controle()["feito"], "")

    def test_painel_recebe_a_mesma_planilha_mesmo_com_a_do_sharepoint_aberta(self):
        self.rodar(datetime(2027, 1, 1, 6, 0, tzinfo=rp.BRASILIA))
        for mes in ("122026", "012027"):
            self.assertEqual(self.no_painel[mes], self.arquivos[f"{GERAL}/PARADAS/RELATORIO MOTORISTAS {mes}.xlsx"])
        self.no_painel = {}
        self.erro_ao_gravar = "HTTP 423"
        self.rodar(datetime(2027, 1, 1, 8, 0, tzinfo=rp.BRASILIA))
        self.assertEqual(set(self.no_painel), {"122026", "012027"})

    def test_painel_fora_do_ar_nao_perde_as_paradas(self):
        self.erro_no_painel = "Enviar o relatorio ao painel: HTTP 500"
        log = self.rodar(datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA))
        self.assertIn("proxima execucao", log)
        self.assertTrue(self.paradas())
        self.assertEqual(self.controle()["feito"], "")

    def test_relatorio_com_codigo_nome_e_endereco(self):
        self.rodar(datetime(2026, 12, 31, 6, 0, tzinfo=rp.BRASILIA))
        z = zipfile.ZipFile(io.BytesIO(self.arquivos[f"{GERAL}/PARADAS/RELATORIO MOTORISTAS 122026.xlsx"]))
        textos = z.read("xl/sharedStrings.xml").decode()
        for esperado in ("Código do cliente", "CLIENTE 1", "RUA UM 10"):
            self.assertIn(esperado, textos)

    def test_mes_novo_ja_tem_planilha_para_o_botao_do_painel(self):
        self.rodar(datetime(2027, 1, 1, 6, 0, tzinfo=rp.BRASILIA))
        for mes, vazio in (("122026", False), ("012027", True)):
            z = zipfile.ZipFile(io.BytesIO(self.arquivos[f"{GERAL}/PARADAS/RELATORIO MOTORISTAS {mes}.xlsx"]))
            self.assertEqual("Ainda sem paradas" in z.read("xl/sharedStrings.xml").decode(), vazio)

    def test_sem_chave_fica_desligado(self):
        with mock.patch.dict(os.environ, {"INFLEET_TOKEN": ""}), mock.patch.object(rp, "obter_token") as t:
            rp.main()
        t.assert_not_called()


if __name__ == "__main__":
    unittest.main()
