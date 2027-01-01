import json
import unittest
from datetime import date
from unittest import mock

import volumes_comodato as vol
from revendas import GUARAI

CAB = "Pedido;Cliente;Canc;Dt.Pedido;Descr. Produto;Qtd.CX Liq.;Qtd.Un Liq.;NF;Ocorr;QTD/UND;"
HNK600 = "CERV HEINEKEN PIL 0,60GFA RT 24UN"
BASE = "Regiao;Numero;Vend(1);\n0100;0001;0101;\n0100;0002;0102;\n0100;0003;0999;"
DEZ, JAN = date(2026, 12, 1), date(2027, 1, 1)


def item(cx="00010", un="00000", desc=HNK600, cli="0100-0001", canc="008", dia="05/12/2026", nf="000123", ocorr="001", na_caixa="00024"):
    return f"1;{cli};{canc};{dia};{desc};{cx};{un};{nf};{ocorr};{na_caixa};"


def somar(*itens, mes=DEZ):
    return vol.somar("\n".join([CAB, *itens]), mes)


class TestProduto(unittest.TestCase):
    def test_descricao_do_erp_para_a_ficha(self):
        for desc, na_caixa, nome in (
            (HNK600, 24, "HEINEKEN 600 ML (RGB)"),
            ("CERV HEINEKEN PIL 0,6GFA DESC 12UNPBR", 12, "HEINEKEN 600 ML (OW)"),
            ("CERV HEINEKEN 0,0% 0,350LTSLEEKDES12UNPB", 12, "HEINEKEN LT ZERO 350ML"),
            ("CERV HEINEKEN 0,0% 0,330GFA DES 4X6UNPBR", 24, "HEINEKEN LN 0% 330ML"),
            ("CERV AMSTEL PIL 1LGFA RT 12UN", 12, "AMSTEL 1000ML (RGB)"),
            ("CERV GLACIAL PILS 0,60LGFA 24U", 24, "GLACIAL 600 ML (RGB)"),
            ("CERV AMSTEL ULTRA 0,269LT 12UNPBR", 12, "AMSTEL ULTRA LT 269 ML"),
            ("CERV BADEN PILCRIST 0,350LT SLEK2X6UNPBR", 12, "BADEN LT CRISTAL 350ML"),
            ("CHOP HEINEKEN PIL 50LBARRIL RT", 1, "DRAFT HEINEKEN (CHOPP)"),
            ("REFR FYS LIMAO ZERO 0,350LT DESC 12UNPBR", 12, "FYS (REFRIGERANTE)"),
            ("AGUA SCHIN MINER C/GAS 0,50LPET 12UN PBR", 12, "ÁGUA (C/ GÁS)"),
        ):
            self.assertEqual(vol.produto_da_ficha(desc, na_caixa), nome, desc)

    def test_o_que_a_ficha_nao_tem(self):
        for desc, na_caixa in (("CERV HEINEKEN 0,0% 0,269LT DESC 8UN PBR", 8), ("CERV HEINEKEN ULT 0,350LT CART12UN PBR", 12),
                               ("CERV AMSTEL ULTRA 0,350LT SLK SHR12UNPBR", 12), ("CERV BADEN WITBIER 0,350LT SLEEK2X6UNPBR", 12),
                               ("DRAFT BEER HEINEKEN PIL 5L DESC 2UNPBR", 2), ("GARRAFA HEINEKEN 0,60L(IM)", 1)):
            self.assertEqual(vol.produto_da_ficha(desc, na_caixa), "", desc)


class TestSoma(unittest.TestCase):
    def test_so_venda_faturada_do_mes(self):
        s = somar(item(), item("00002", "00012"), item(canc="009"), item(nf="000000000", canc="006"), item(ocorr="002"),
                  item(dia="30/11/2026"), item("00000"), item(desc="COPO HEINEKEN STAR GLASS 0.250", cx="00003"))
        self.assertEqual(s, {"ate": "2026-12-05", "fora": 3.0, "clientes": {"01000001": {"HEINEKEN 600 ML (RGB)": 12.5}}})

    def test_cada_vendedor_so_com_a_propria_carteira(self):
        meses = {"2026-12": somar(item(), item("00007", cli="0100-0002"), item(cli="0100-0003"))}
        arquivos = {c: json.loads(t) for c, t in vol.montar_arquivos("3674", meses, vol.carteiras(BASE)).items()}
        self.assertEqual(set(arquivos), {f"3674/{p}/{vol.ARQUIVO}" for p in ("GERAL", "101", "102")})
        do_101 = arquivos[f"3674/101/{vol.ARQUIVO}"]
        self.assertEqual(do_101["carteira"], ["01000001"])
        self.assertEqual(list(do_101["meses"]["2026-12"]["clientes"]), ["01000001"])
        self.assertEqual(len(arquivos[f"3674/GERAL/{vol.ARQUIVO}"]["meses"]["2026-12"]["clientes"]), 3)


class TestEnvio(unittest.TestCase):
    def setUp(self):
        self.biblioteca, self.gravados = {}, []
        self.site = {f"{vol.BASE}/Base Clientes/CLIENTES 3675.CSV": BASE,
                     f"{vol.BASE}/Pedidos/PEDIDOS 3675 122026.CSV": "\n".join([CAB, item()])}

    def rodar(self, hoje):
        def ler(_t, _b, caminho):
            if caminho not in self.biblioteca:
                raise vol.ArquivoNaoEncontrado("x")
            return self.biblioteca[caminho]

        def consultar(_t, caminho):
            if caminho not in self.site:
                raise vol.ArquivoNaoEncontrado("x")
            return str(hash(self.site[caminho]))

        def gravar(_t, _b, caminho, conteudo):
            self.biblioteca[caminho] = conteudo
            self.gravados.append(caminho)
        with mock.patch.multiple(vol, ler_da_biblioteca=ler, consultar=consultar, gravar_na_biblioteca=gravar,
                                 baixar=lambda _t, c: (self.site[c].encode("latin-1"), "")):
            self.gravados.clear()
            vol.enviar_revenda("t", "b", GUARAI, hoje)
        return json.loads(self.biblioteca[f"3675/101/{vol.ARQUIVO}"])["meses"]

    def test_mes_sem_arquivo_nao_vira_zero_e_nada_novo_nao_grava(self):
        self.assertEqual(list(self.rodar(JAN)), ["2026-12"])
        self.rodar(JAN)
        self.assertEqual(self.gravados, [])

    def test_mes_anterior_vai_para_historico_ou_some(self):
        antes = self.rodar(JAN)
        texto = self.site.pop(f"{vol.BASE}/Pedidos/PEDIDOS 3675 122026.CSV")
        self.site[f"{vol.BASE}/Pedidos/PEDIDOS 3675 012027.CSV"] = "\n".join([CAB, item("00004", dia="04/01/2027")])
        depois = self.rodar(date(2027, 1, 5))
        self.assertEqual(depois["2026-12"], antes["2026-12"])
        self.assertEqual(depois["2027-01"]["clientes"], {"01000001": {"HEINEKEN 600 ML (RGB)": 4.0}})
        self.site[f"{vol.BASE}/Pedidos/Historico/PEDIDOS 3675 122026.CSV"] = texto
        self.assertEqual(self.rodar(date(2027, 1, 5)), depois)

    def test_virada_do_mes(self):
        self.site[f"{vol.BASE}/Pedidos/PEDIDOS 3675 012027.CSV"] = "\n".join([CAB, item("00004", dia="04/01/2027")])
        self.rodar(date(2027, 1, 31))
        self.assertEqual(list(self.rodar(date(2027, 2, 1))), ["2027-01"])


if __name__ == "__main__":
    unittest.main()
