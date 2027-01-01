import io
import json
import os
import random
import re
import tempfile
import unittest
from datetime import date, datetime
from unittest import mock

import publicar_pedidos as pp
import route_optimizer
from test_pedidos_parser import CAB_CLI, CAB_PED, cliente, pedido

CLIENTES = "\n".join([CAB_CLI, cliente(1), cliente(2, x="", y="")])


def pedidos(mot="720"):
    return "\n".join([CAB_PED, *(pedido(f"000{n}", f"0001-000{n}", dia="28/12/2026", mot=mot) for n in (1, 2))])


class TestAtualizar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = tmp.name
        os.makedirs(f"{self.docs}/historico")
        self.manifesto("2026-12-27")
        # Sem rede: distancia em linha reta.
        for alvo in (mock.patch.object(route_optimizer.urllib.request, "urlopen", side_effect=OSError),
                     mock.patch.object(pp, "INICIO", date(2026, 12, 1))):
            alvo.start()
            self.addCleanup(alvo.stop)
        self.estado, self.contatos = {}, {}

    def manifesto(self, *dias):
        with open(f"{self.docs}/historico/manifest.json", "w") as f:
            json.dump([{"data": d, "data_br": d, "rotas": 1, "gerado_em": ""} for d in dias], f)

    def rodar(self, hora, mot="720"):
        return pp.atualizar([pedidos(mot)], CLIENTES, self.docs, self.estado,
                            datetime(2026, 12, 28, hora, tzinfo=pp.BRASILIA), -7.2, -48.2, contatos=self.contatos)

    def test_dia_corrente_so_vira_tela_inicial_depois_da_hora(self):
        self.assertEqual(len(self.rodar(12)), 1)
        self.assertTrue(os.path.isfile(f"{self.docs}/historico/2026-12-28/index.html"))
        self.assertFalse(os.path.exists(f"{self.docs}/index.html"))
        self.assertEqual(self.rodar(13), [])
        self.assertIn("tela inicial", self.rodar(17)[0])
        self.assertTrue(os.path.isfile(f"{self.docs}/index.html"))
        self.assertEqual(self.rodar(18), [])

    def test_nome_do_cadastro_nao_quebra_a_pagina(self):
        with mock.patch(__name__ + ".CLIENTES", CLIENTES.replace("BAR 1", "</script><b>")):
            self.assertIn("</script><b>", CLIENTES)
            self.rodar(20)
        for nome in ("rotas/ABC-1D23-Motorista-720.html", "painel.html", "admin.html"):
            with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                self.assertNotIn("</script><b>", f.read())

    def test_nota_fiscal_na_rota_e_nos_paineis(self):
        # Nota emitida depois: a pagina do dia e' refeita.
        com_nota = pedidos("720").replace("000000010", "000045120")
        for texto, notas in ((pedidos("720"), ["10"]), (com_nota, ["45120"])):
            with mock.patch(__name__ + ".pedidos", lambda mot, texto=texto: texto):
                self.rodar(20)
            for nome, dado in (("rotas/ABC-1D23-Motorista-720.html", "PARADAS"), ("painel.html", "ROTAS"),
                               ("vendas.html", "ROTAS"), ("admin.html", "ROTAS_HOJE"), ("analista.html", "ROTAS_HOJE")):
                with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                    lista = json.loads(re.search(rf"const {dado} = (.*);", f.read())[1])
                parada = (lista if dado == "PARADAS" else lista[0]["paradas"])[0]
                self.assertEqual(list(parada["notas"].values())[0], notas, nome)

    def test_cliente_em_duas_cargas_avisa_so_a_gestao(self):
        duas = pedidos() + "\n" + pedido("0009", "0001-0001", dia="28/12/2026", mot="721", rom="20261228002", placa="XYZ9A88")
        with mock.patch(__name__ + ".pedidos", lambda mot: duas):
            self.rodar(20)
        for nome, avisa in (("painel.html", True), ("admin.html", True), ("vendas.html", False),
                            ("analista.html", False), ("index.html", False)):
            with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                pagina = f.read()
            self.assertEqual('id="duasCargas"' in pagina, avisa, nome)
            self.assertEqual("mostrarDuasCargas(" in pagina, avisa, nome)
            self.assertEqual('PLACAS_SEM_AVISO = ["QKA-2010", "RAS-6161"];' in pagina, avisa, nome)
            self.assertNotIn("[edicao]", pagina)
            if avisa:
                rotas = json.loads(re.search(r"const ROTAS(?:_HOJE)? = (.*);", pagina)[1])
                com_pedido = {(r["id"], p["codigo"]) for r in rotas for p in r["paradas"] if "vendedores" in p}
                self.assertEqual({c for _, c in com_pedido}, {"00010001"})
                self.assertEqual(len(com_pedido), 2)

    def test_exclusao_fica_fechada_atras_do_botao(self):
        self.rodar(20)
        for nome in ("admin.html", "analista.html", "painel.html", "vendas.html"):
            with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                pagina = f.read()
            self.assertEqual('id="btnExcluirTodas"' in pagina, nome == "admin.html", nome)
            self.assertNotRegex(pagina, r"<details[^>]* open")
            self.assertNotIn("card.open = true", pagina)
            self.assertNotIn("Corrija motorista", pagina)
            self.assertIn('<span class="ao-abrir">Ver mapa das entregas', pagina)
            if nome == "admin.html":
                gaveta = pagina[pagina.index('<details class="gaveta" id="gavetaExclusao">'):pagina.index("Ajustar rotas de hoje</h2>")]
                for dentro in ('id="listaExclusao"', 'id="btnExcluirTodas"', 'id="btnRecolocarTodas"'):
                    self.assertIn(dentro, gaveta)

    def test_painel_acompanha_rota_finalizada_e_vendas_nao_reabre(self):
        self.rodar(20)
        paginas = {}
        for nome in ("painel.html", "vendas.html"):
            with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                paginas[nome] = f.read()
            self.assertIn("collection('rotas_finalizadas').where", paginas[nome])
        self.assertIn("reaberta_em: ", paginas["painel.html"])
        self.assertNotIn("reaberta_em: ", paginas["vendas.html"])
        with open("docs/app.js", encoding="utf-8") as f:
            self.assertIn("db.collection('rotas_finalizadas')", f.read())

    def test_rota_entrega_o_mapa_para_a_posicao_ao_vivo(self):
        self.rodar(20)
        with open(f"{self.docs}/rotas/ABC-1D23-Motorista-720.html", encoding="utf-8") as f:
            self.assertIn("window.mapaDaRota = { mapa, pontos };\ndispatchEvent(new Event('mapa-pronto'));", f.read())

    def test_painel_carrega_os_caminhoes_ao_vivo(self):
        self.rodar(20)
        for pasta, raiz in (("", ""), ("/historico/2026-12-28", "../../")):
            # Posicao e' so' da gestao: nunca no supervisor de vendas.
            for nome, tem in (("painel", True), ("admin", True), ("analista", False), ("vendas", False)):
                with open(f"{self.docs}{pasta}/{nome}.html", encoding="utf-8") as f:
                    self.assertEqual(f'<script src="{raiz}caminhoes.js"></script>' in f.read(), tem or nome == "vendas", nome)

    def test_contatos_do_whatsapp(self):
        def c(titulo, tel="63999990001", revenda="Araguaína"):
            return {"Title": titulo, "Telefone": tel, "Revenda": revenda}
        contatos = pp.montar_contatos([
            c("Vendedor 101"), c("Vendedor 0102", "(63) 99999-0002"), c("Supervisor 400", "5563999990400"),
            c("Supervisor 100"), c("Diretoria", revenda="Todas"), c("Faturamento Araguaína"),
            c("Vendedor 201", revenda="Guaraí"), c("Vendedor 103", "9999"), c("Vendedor 104", None)])
        self.assertEqual(contatos, {"101": "5563999990001", "102": "5563999990002", "400": "5563999990400"})
        self.assertEqual(pp.montar_contatos([c("Vendedor 201", revenda="guarai "), c("Supervisor 200", revenda="Guaraí"),
                                             c("Supervisor 400", revenda="Guaraí"), c("Vendedor 101")], pp.OUTRAS[0]),
                         {"201": "5563999990001", "200": "5563999990001"})
        self.contatos = contatos
        self.rodar(20)
        with open(f"{self.docs}/rotas/ABC-1D23-Motorista-720.html", encoding="utf-8") as f:
            self.assertIn('TELEFONES_AVISO = {"101": "5563999990001", "400": "5563999990400"};', f.read())
        self.contatos = {"101": "5563999990009"}
        self.assertEqual(len(self.rodar(20)), 1)
        # O estado vai para o repositorio, que e' publico.
        self.assertNotRegex(json.dumps(self.estado), r"55639\d")
        # Lista fora do ar: nada e' refeito a' toa; o dia que mudou sai sem telefone e volta com ele depois.
        self.contatos = None
        self.assertEqual(self.rodar(20), [])
        self.assertEqual(len(self.rodar(20, mot="721")), 1)
        self.assertEqual(self.rodar(20, mot="721"), [])
        self.contatos = {"101": "5563999990009"}
        self.assertEqual(len(self.rodar(20, mot="721")), 1)
        self.assertEqual(self.rodar(20, mot="721"), [])

    def test_dia_que_saiu_pelo_drive_e_refeito_pelos_pedidos(self):
        self.manifesto("2026-12-28")
        self.assertEqual(len(self.rodar(20)), 1)
        self.assertEqual(self.rodar(20), [])

    def test_dia_anterior_ao_inicio_fica_como_esta(self):
        self.manifesto("2026-12-28")
        with mock.patch.object(pp, "INICIO", date(2026, 12, 29)):
            self.assertEqual(self.rodar(20), [])

    def test_mudanca_de_motorista_refaz_o_dia(self):
        self.rodar(20)
        self.assertEqual(len(self.rodar(20, mot="721")), 1)
        self.assertEqual(os.listdir(f"{self.docs}/rotas"), ["ABC-1D23-Motorista-721.html"])

    def test_cliente_sem_coordenada_aparece_na_lista_e_na_rota(self):
        self.rodar(20)
        for nome in ("index.html", "rotas/ABC-1D23-Motorista-720.html"):
            with open(f"{self.docs}/{nome}", encoding="utf-8") as f:
                self.assertIn("BAR 2 (00010002, pedido 0002)", f.read())

    def test_cliente_sem_coordenada_tem_os_botoes_no_fim_da_lista(self):
        self.rodar(20)
        paradas = self.paradas("ABC-1D23-Motorista-720")
        self.assertEqual([(p["seq"], p["codigo"], p["lat"] is None) for p in paradas],
                         [(1, "00010001", False), (2, "00010002", True)])

    def test_cliente_em_duas_cargas_tem_marcacao_separada(self):
        texto = "\n".join([CAB_PED, pedido("0001", "0001-0001", dia="28/12/2026", rom="20261228001"),
                            pedido("0002", "0001-0001", dia="28/12/2026", rom="20261228002", placa="DEF4G56"),
                            pedido("0003", "0001-0003", dia="28/12/2026", rom="20261228002", placa="DEF4G56")])
        pp.atualizar([texto], "\n".join([CAB_CLI, cliente(1), cliente(3)]), self.docs, {}, datetime(2026, 12, 28, 20), -7.19, -48.2)
        self.assertEqual([p.get("chave") for p in self.paradas("ABC-1D23-Motorista-720")], ["20261228001-00010001"])
        self.assertEqual({p["codigo"]: p.get("chave") for p in self.paradas("DEF-4G56-Motorista-720")},
                         {"00010001": "20261228002-00010001", "00010003": None})

    def paradas(self, pagina):
        with open(f"{self.docs}/rotas/{pagina}.html", encoding="utf-8") as f:
            return json.loads(re.search(r"const PARADAS = (\[.*\]);", f.read())[1])

    def test_falha_em_araguaina_nao_segura_as_outras(self):
        feitas = []

        def atualizar(token, revenda, docs, paginas, estado, *resto):
            if revenda.codigo == "3674":
                raise pp.SharePointError("HTTP 503")
            feitas.append(revenda.codigo)
            estado["momento"] = "x"
        gravado = io.StringIO()
        gravado.close = lambda: None
        with mock.patch.multiple(pp, obter_token=lambda: "t", ler_lista=lambda *a: [],
                                 atualizar_revenda=atualizar, open=lambda *a, **k: gravado, create=True), \
                mock.patch.dict("os.environ", ORIGEM_LAT="-7", ORIGEM_LON="-48"), \
                mock.patch.object(pp.os.path, "isfile", return_value=False), \
                mock.patch("sys.stderr"), self.assertRaises(SystemExit) as fim:
            pp.main()
        self.assertEqual((fim.exception.code, feitas), (pp.SO_AS_OUTRAS, ["3675", "2737"]))
        self.assertEqual(json.loads(gravado.getvalue())["revendas"]["2737"], {"momento": "x"})

    def test_mes_anterior_so_nos_primeiros_dias(self):
        self.assertEqual([c[-10:-4] for c in pp.arquivos_de_pedidos(date(2027, 1, 1))], ["012027", "122026"])
        self.assertEqual(len(pp.arquivos_de_pedidos(date(2027, 1, 6))), 1)


class TestOrdemDasParadas(unittest.TestCase):
    def test_nunca_mais_longa_que_a_do_arquivo_nem_que_a_mais_proxima(self):
        sorteio = random.Random(1)
        for n in (1, 2, 3, 7, 12):
            pontos = [(sorteio.uniform(-8, -7), sorteio.uniform(-49, -48)) for _ in range(n + 1)]
            matriz = route_optimizer._matriz_haversine(pontos)
            # ida e volta diferentes, como na rua de mao unica
            matriz = [[d * sorteio.uniform(1, 1.3) for d in linha] for linha in matriz]
            ordem = route_optimizer._melhor_ordem(matriz)
            self.assertEqual(sorted(ordem), list(range(1, n + 1)))
            total = route_optimizer._comprimento(ordem, matriz)
            for outra in (list(range(1, n + 1)), route_optimizer._mais_proximo(matriz)):
                self.assertLessEqual(total, route_optimizer._comprimento(outra, matriz) + 1e-6)


if __name__ == "__main__":
    unittest.main()
