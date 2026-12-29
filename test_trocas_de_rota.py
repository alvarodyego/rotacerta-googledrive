import unittest
from datetime import date
from unittest import mock

import trocas_de_rota as tr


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
        with mock.patch.object(tr, "_consultar", return_value=docs):
            self.assertEqual(tr.ler_trocas(date(2026, 12, 22)),
                             {"2026-12-29": {"R1": ["722", "DEF-4G56"], "R2": ["", "ABC-1234"]}})


if __name__ == "__main__":
    unittest.main()
