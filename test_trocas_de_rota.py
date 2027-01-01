import unittest
from datetime import date
from unittest import mock

import trocas_de_rota as tr
from revendas import ARAGUAINA, ARAGUATINS, GUARAI


def doc(**campos):
    return {"fields": {c: ({"nullValue": None} if v is None else {"stringValue": v}) for c, v in campos.items()}}


class TestTrocas(unittest.TestCase):
    def test_so_passa_troca_valida(self):
        docs = [
            doc(data="2026-12-29", rota_id="R1", motorista_numero="0722", veiculo="def4g56"),
            doc(data="2026-12-29", rota_id="R2", motorista_numero=None, veiculo="ABC-1234"),
            doc(data="2026-12-29", rota_id="R3", motorista_numero=None, veiculo=None),
            doc(data="2026-12-29", rota_id="R4", motorista_numero="=1+1", veiculo="=HYPERLINK(1)"),
            doc(data="ontem", rota_id="R5", motorista_numero="722"),
            {"fields": {"rota_id": {"integerValue": "1"}}}, {},
        ]
        with mock.patch.object(tr, "consultar_ajustes", return_value=docs):
            self.assertEqual(tr.ler_trocas(date(2026, 12, 22)),
                             {"2026-12-29": {"R1": ["722", "DEF-4G56"], "R2": ["", "ABC-1234"]}})

    def test_cada_revenda_so_ve_as_proprias_trocas(self):
        docs = [doc(data=dia, rota_id="R1", motorista_numero=m)
                for dia, m in (("2026-12-29", "722"), ("2026-12-29_3675", "784"), ("2026-12-29_9999", "701"))]
        with mock.patch.object(tr, "consultar_ajustes", return_value=docs):
            self.assertEqual([tr.ler_trocas(date(2026, 12, 22), r) for r in (ARAGUAINA, GUARAI, ARAGUATINS)],
                             [{"2026-12-29": {"R1": ["722", ""]}}, {"2026-12-29": {"R1": ["784", ""]}}, {}])

    def test_rota_excluida_e_cliente_retirado(self):
        def fora(*codigos, **kw):
            d = doc(data="2026-12-29", **kw)
            d["fields"]["removidos"] = {"arrayValue": {"values": [{"stringValue": c} for c in codigos]}}
            return d
        docs = [doc(data="2026-12-29", rota_id="excluida_R1", pagina="X"), fora("00010001", "=1", rota_id="R1", veiculo="ABC-1234"),
                fora("00010002", rota_id="R2"), fora(rota_id="R3")]
        with mock.patch.object(tr, "consultar_ajustes", return_value=docs):
            do_dia = tr.ler_trocas(date(2026, 12, 22))["2026-12-29"]
        self.assertEqual(do_dia, {"R1": ["", "ABC-1234", tr.TUDO], "R2": ["", "", "00010002"]})
        self.assertEqual([tr.saiu_da_rota(do_dia, *x) for x in (("R1", "1"), ("R2", "00010002"), ("R2", "1"), ("R9", "1"))],
                         [True, True, False, False])


if __name__ == "__main__":
    unittest.main()
