"""python -m unittest test_pedidos_parser -- so' dados inventados."""
import unittest
from datetime import date

from pedidos_parser import (
    PedidosError, ler_acertos, ler_clientes, montar_cargas, normalizar_telefone, rotas_das_cargas,
    separar_ignoradas,
)

CAB_CLI = ("Regiao;Numero;Sigla;Razao Social;||FAT-Tipo;Logradouro;Nº;Municipio;Bairro;UF;CEP;"
           "||ENT-Tipo;Logradouro;Nº;Municipio;Bairro;UF;CEP;Coorden-X;Coorden-Y;")
CAB_PED = ("Pedido;Romaneio;Cliente;Vendedor;Placa;Mot;Ajud1;Dt.Pedido;NF;"
           "Dt.Acerto;Quant CX;Quant UN;Retorno CX;Retorno UN;Ocorr;")


def cliente(numero, x=" -7.100000", y="-48.200000"):
    return (f"0001;{numero};BAR {numero};RAZAO;||RUA;FATURA;1;X;X;TO;0;"
            f"||RUA;ENTREGA;000022;ARAGUAINA;CENTRO;TO;77800000;{x};{y};")


def pedido(num, cli, rom="20261218001", placa="ABC1D23", mot="720", dia="18/12/2026", nf="000000010",
           acerto="00/00/0000", quant="2;0", retorno="0;0", ocorr="001"):
    return f"20261218{num};{rom};{cli};101;{placa} ;{mot};623;{dia};{nf};{acerto};{quant};{retorno};{ocorr};"


def montar(*pedidos, clientes=None):
    base = ler_clientes("\n".join([CAB_CLI, *(clientes or [cliente(1), cliente(2)])]))
    return montar_cargas("\n".join([CAB_PED, *pedidos]), base, date(2026, 12, 18))


class TestPedidos(unittest.TestCase):
    def test_parada_completa(self):
        carga = montar(pedido("0001", "0001-0001"))["20261218001"]
        e = carga.entregas[0]
        self.assertEqual((e.veiculo, e.motorista_nome, e.codigo_cliente), ("ABC-1D23", "MOTORISTA 720", "00010001"))
        self.assertEqual((e.latitude, e.longitude), (-7.1, -48.2))
        self.assertEqual(e.endereco, "RUA ENTREGA 22 - CENTRO - ARAGUAINA/TO - CEP 77800000")
        self.assertEqual((carga.ajudante, carga.vendedores, carga.notas),
                         ("623", {"202612180001": "101"}, {"202612180001": ["10"]}))

    def test_itens_e_pedidos_do_mesmo_cliente_viram_uma_parada(self):
        carga = montar(pedido("0001", "0001-0001"), pedido("0001", "0001-0001"),
                       pedido("0002", "0001-0001", nf="000000011"))["20261218001"]
        self.assertEqual([e.pedido_num for e in carga.entregas], ["0001 / 0002"])
        self.assertEqual(carga.notas, {"202612180001": ["10"], "202612180002": ["11"]})

    def test_notas_de_cada_pedido_na_parada(self):
        carga = montar(pedido("0001", "0001-0001"), pedido("0001", "0001-0001"), pedido("0001", "0001-0001", nf="000000012"),
                       pedido("0002", "0001-0001", nf="000000000"), pedido("0003", "0001-0002", nf=""))["20261218001"]
        self.assertEqual([e.notas for e in carga.entregas], [{"0001": ["10", "12"], "0002": []}, {"0003": []}])

    def test_vendedor_de_cada_pedido_na_parada(self):
        carga = montar(pedido("0001", "0001-0001"), pedido("0001", "0001-0001"),
                       pedido("0002", "0001-0001").replace(";101;", ";0102;"))["20261218001"]
        self.assertEqual(carga.entregas[0].vendedores, {"101": ["0001"], "102": ["0002"]})

    def test_sem_carga_ou_de_outro_dia_fica_fora(self):
        self.assertEqual(montar(pedido("0001", "0001-0001", placa=""), pedido("0002", "0001-0001", rom=""),
                                pedido("0003", "0001-0001", dia="17/12/2026")), {})

    def test_sem_coordenada_nao_vai_para_o_mapa_nem_some(self):
        cargas = montar(pedido("0001", "0001-0001"), pedido("0002", "0001-0002"), pedido("0003", "0009-0009"),
                        clientes=[cliente(1, "0.000000", "0.000000"), cliente(2, "-48.2", "-7.1")])
        self.assertEqual(len(cargas["20261218001"].sem_coordenada), 3)
        self.assertEqual(rotas_das_cargas(cargas), {})

    def test_sem_motorista(self):
        self.assertEqual(montar(pedido("0001", "0001-0001", mot=""))["20261218001"].entregas[0].motorista_nome, "")

    def test_placas_ignoradas(self):
        clientes = [cliente(n) for n in range(1, 13)]
        grande = [pedido(f"{n:04}", f"0001-{n:04}", rom="R9", placa="XXX4444") for n in range(1, 13)]
        cargas = montar(pedido("0050", "0001-0001", mot="799"), pedido("0051", "0001-0001", rom="R2", placa="CEV1234"),
                        *grande, clientes=clientes)
        validas, suspeitas = separar_ignoradas(cargas)
        self.assertEqual(list(validas), ["20261218001"])  # 799 em placa real continua
        self.assertEqual([c.romaneio for c in suspeitas], ["R9"])

    def test_placa_que_so_sai_com_venda(self):
        def oll(num, cli, rom, ocorr):
            return pedido(num, cli, rom=rom, placa="OLL3030", ocorr=ocorr)
        validas, _ = separar_ignoradas(montar(
            oll("0001", "0001-0001", "R1", "001"), oll("0002", "0001-0001", "R1", "208"),
            oll("0003", "0001-0002", "R1", "208"), oll("0004", "0001-0002", "R2", "059"),
            pedido("0005", "0001-0002", rom="R3", ocorr="059")))
        self.assertEqual(sorted(validas), ["R1", "R3"])  # em placa comum, tudo entra
        # Fica so' o cliente com venda, com a bonificacao dele junto.
        self.assertEqual([e.pedido_num for e in validas["R1"].entregas], ["0001 / 0002"])

    def test_coluna_faltando_avisa(self):
        with self.assertRaisesRegex(PedidosError, "Romaneio"):
            montar_cargas("Pedido;Cliente\n1;2", {}, date(2026, 12, 18))

    def test_acerto_do_financeiro(self):
        def acerto(*retornos, data="21/12/2026"):
            linhas = [pedido("0001", "0001-0001", acerto=data, quant=q, retorno=r) for q, r in retornos]
            return ler_acertos("\n".join([CAB_PED, *linhas])).get("202612180001")
        self.assertEqual(acerto(("2;0", "0;0"), ("1;0", "0;0")), ("2026-12-21", "Entregue"))
        self.assertEqual(acerto(("2;0", "2;0"), ("0;6", "0;6")), ("2026-12-21", "Devolução"))
        self.assertEqual(acerto(("2;0", "2;0"), ("1;0", "0;0"))[1], "Devolução parcial")
        self.assertEqual(acerto(("2;0", "1;0"))[1], "Devolução parcial")
        self.assertIsNone(acerto(("2;0", "0;0"), data="00/00/0000"))


class TestNormalizar(unittest.TestCase):
    def test_formatos(self):
        for entrada, saida in {
            "063-99999-0001": "5563999990001",
            "063-03414-0001": "556334140001",      # fixo
            "063-09201-0001": "5563992010001",     # celular sem o nono digito
            "639-09201-0001": "5563992010001",     # DDD com 3 digitos
            "630-99201-0001": "5563992010001",
            "000-00000-0000": "", "000-99201-0001": "", "063-00201-0001": "",
            "063-99999-9999": "", "597-00729-0001": "", "": "", "sem numero": "",
        }.items():
            self.assertEqual(normalizar_telefone(entrada), saida, entrada)


class TestBase(unittest.TestCase):
    def test_telefones_da_base_chegam_na_parada(self):
        base = "\n".join([CAB_CLI + "Fone(1);Fone(2);",
                          cliente(1) + "063-99999-0001;063-99999-0001;", cliente(2) + "000-00000-0000;063-03414-0001;"])
        cargas = montar_cargas("\n".join([CAB_PED, pedido("0001", "0001-0001"), pedido("0002", "0001-0002")]),
                               ler_clientes(base), date(2026, 12, 18))
        self.assertEqual([e.telefones for e in cargas["20261218001"].entregas], [["5563999990001"], ["556334140001"]])

    def test_coordenada_sem_o_primeiro_algarismo(self):
        vizinhos = [cliente(n) for n in (1, 2, 3)]
        def ponto(linhas):
            c = ler_clientes("\n".join([CAB_CLI, *linhas]))["00010009"]
            return c.latitude, c.longitude
        self.assertEqual(ponto([*vizinhos, cliente(9, "-0.110000", "-8.210000")]), (-7.11, -48.21))
        # Sem vizinhos para comparar, ou longe deles, fica fora do mapa.
        self.assertEqual(ponto([cliente(1), cliente(9, "-0.110000", "-8.210000")]), (None, None))
        self.assertEqual(ponto([*vizinhos, cliente(9, "-0.110000", "-9.900000")]), (None, None))

    def test_sem_as_colunas_a_rota_sai_sem_telefone(self):
        self.assertEqual(ler_clientes("\n".join([CAB_CLI, cliente(1)]))["00010001"].telefones, [])


if __name__ == "__main__":
    unittest.main()
