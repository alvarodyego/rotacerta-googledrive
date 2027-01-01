import json
import unittest
from unittest import mock

import indice_devolucao as ind

CAB = "Pedido;Romaneio;Cliente;Placa;Mot;Dt.Pedido;Ocorr;Vlr Total;Vlr Retorno;"


def item(total, retorno="0,0000", rom="20270104001", cli="0001-0001", placa="ABC1D23", mot="0720", dia="04/01/2027", ocorr="001", ped="202701040001"):
    return f"{ped};{rom};{cli};{placa};{mot};{dia};{ocorr};{total};{retorno};"


def calcular(*itens, trocas=None):
    somas = {}
    ind.somar("\n".join([CAB, *itens]), "3674", trocas or {}, somas)
    return {mes: {c: tuple(n.values()) for c, n in i.items()} for mes, i in ind.resultados(somas).items()}


class TestIndice(unittest.TestCase):
    def test_soma_os_itens_por_motorista(self):
        self.assertEqual(calcular(item("1.000,0000"), item("3000,0000", "100,0000"), item("500,0000", mot="721", placa="XYZ9A88")),
                         {"2027-01": {"720": (2.5, 1, 1), "721": (0.0, 1, 0)}})

    def test_fora_das_rotas_nao_conta(self):
        self.assertEqual(calcular(item("10,00", placa="XXX4444"), item("10,00", rom=""), item("10,00", placa=""),
                                  item("10,00", placa="OLL3030", cli="0001-0009", ocorr="052"), item("10,00", mot="")), {})

    def test_pedido_conta_uma_vez_e_se_repete_entre_revendas(self):
        somas = {}
        for revenda in ("3674", "3675"):
            ind.somar("\n".join([CAB, item("50,00", "10,00"), item("50,00"), item("100,00", ped="202701040002")]), revenda, {}, somas)
        self.assertEqual(ind.resultados(somas), {"2027-01": {"720": {"devolucao": 5.0, "pedidos": 4, "devolvidos": 2}}})

    def test_troca_do_painel_e_cliente_retirado(self):
        itens = item("100,00", "10,00"), item("100,00", "100,00", cli="0001-0002")
        trocas = {"2027-01-04": {"20270104001": ["729", "", "00010002"]}}
        self.assertEqual(calcular(*itens, trocas=trocas), {"2027-01": {"729": (10.0, 1, 1)}})
        self.assertEqual(calcular(*itens, trocas={"2027-01-04": {"20270104001": ["", "", "*"]}}), {})

    def test_so_a_porcentagem_sai_e_so_quando_muda(self):
        biblioteca, enviados = {}, []

        def ler(_t, _b, caminho):
            if caminho not in biblioteca:
                raise ind.ArquivoNaoEncontrado("x")
            return biblioteca[caminho]

        def versao(_t, caminho):
            if "2737" in caminho:
                raise ind.ArquivoNaoEncontrado("x")
            return "v1"
        # O mesmo romaneio nas duas revendas: a troca de Guarai so' muda o de Guarai.
        trocas = {"3675": {"2027-01-04": {"20270104001": ["784", ""]}}}
        with mock.patch.multiple(ind, obter_token=lambda: "t", ler_trocas=lambda _d, r: trocas.get(r.codigo, {}), ler_da_biblioteca=ler, consultar=versao, enviar=enviados.append,
                                 gravar_na_biblioteca=lambda _t, _b, c, d: biblioteca.update({c: d}),
                                 baixar=lambda _t, _c: ("\n".join([CAB, item("400,00", "10,00")]).encode(), "v1")), \
                mock.patch.dict("os.environ", {"SP_LISTA_CONFIRMACOES": "b"}), mock.patch("builtins.print"):
            ind.main()
            ind.main()
        self.assertEqual(len(enviados), 1)
        self.assertEqual(enviados[0], {"2027-01": {c: {"devolucao": 2.5, "pedidos": 1, "devolvidos": 1} for c in ("720", "784")}})
        self.assertEqual(list(json.loads(biblioteca[ind.ESTADO])), ["resumo"])


if __name__ == "__main__":
    unittest.main()
