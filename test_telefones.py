"""python -m unittest test_telefones -- so' numeros inventados."""
import base64
import os
import unittest
from datetime import date
from unittest import mock

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import telefones as t
from pedidos_parser import ler_clientes, montar_cargas
from sharepoint_client import ArquivoNaoEncontrado, SharePointError
from test_pedidos_parser import CAB_CLI, CAB_PED, cliente, pedido

CHAVE = bytes(range(32))
AMBIENTE = {"SP_LISTA_CONFIRMACOES": "lista", "GITHUB_REPOSITORY": "dono/repo"}


def abrir(chave, codigo, texto):
    dados = base64.b64decode(texto)
    return AESGCM(chave).decrypt(dados[:12], dados[12:], codigo.encode()).decode().strip()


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
            self.assertEqual(t.normalizar(entrada), saida, entrada)


class TestEmbaralhar(unittest.TestCase):
    def test_ida_e_volta_sem_mostrar_quantos_numeros(self):
        um = t.embaralhar(CHAVE, "00010001", ["5563999990001"])
        dois = t.embaralhar(CHAVE, "00010001", ["5563999990001", "556334140001"])
        self.assertEqual(abrir(CHAVE, "00010001", dois), "5563999990001,556334140001")
        self.assertEqual(len(um), len(dois))
        self.assertEqual(um, t.embaralhar(CHAVE, "00010001", ["5563999990001"]))
        for chave, codigo in ((bytes(32), "00010001"), (CHAVE, "00010002")):
            with self.assertRaises(InvalidTag):
                abrir(chave, codigo, um)


class TestBase(unittest.TestCase):
    def test_telefones_da_base_chegam_na_parada(self):
        base = "\n".join([CAB_CLI + "Fone(1);Fone(2);",
                          cliente(1) + "063-99999-0001;063-99999-0001;", cliente(2) + "000-00000-0000;063-03414-0001;"])
        cargas = montar_cargas("\n".join([CAB_PED, pedido("0001", "0001-0001"), pedido("0002", "0001-0002")]),
                               ler_clientes(base), date(2026, 12, 18))
        self.assertEqual([e.telefones for e in cargas["20261218001"].entregas], [["5563999990001"], ["556334140001"]])

    def test_sem_as_colunas_a_rota_sai_sem_telefone(self):
        self.assertEqual(ler_clientes("\n".join([CAB_CLI, cliente(1)]))["00010001"].telefones, [])


@mock.patch.dict(os.environ, AMBIENTE)
class TestChave(unittest.TestCase):
    def test_cria_na_primeira_vez_e_depois_le_a_mesma(self):
        with mock.patch.object(t, "ler_da_biblioteca", side_effect=ArquivoNaoEncontrado), \
                mock.patch.object(t, "gravar_na_biblioteca") as gravar:
            chave = t.obter_chave("token")
        link = gravar.call_args.args[3]
        self.assertTrue(link.startswith(b"https://dono.github.io/repo/index.html#clientes="))
        with mock.patch.object(t, "ler_da_biblioteca", return_value=b"\xef\xbb\xbf" + link + b"\r\n"):
            self.assertEqual(t.obter_chave("token"), chave)

    def test_arquivo_estragado_ou_falha_nao_cria_outra_chave(self):
        for efeito in ({"return_value": b"nada"}, {"side_effect": SharePointError("x")}):
            with mock.patch.object(t, "ler_da_biblioteca", **efeito), \
                    mock.patch.object(t, "gravar_na_biblioteca") as gravar, self.assertRaises(SharePointError):
                t.obter_chave("token")
            gravar.assert_not_called()

    def test_sem_biblioteca_nao_ha_chave(self):
        with mock.patch.dict(os.environ, {"SP_LISTA_CONFIRMACOES": ""}):
            self.assertIsNone(t.obter_chave("token"))


if __name__ == "__main__":
    unittest.main()
