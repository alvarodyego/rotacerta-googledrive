import base64
import json
import os
import tempfile
import unittest
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import receber_fotos as rf
from sharepoint_client import ArquivoNaoEncontrado, SharePointError

JPEG = b"\xff\xd8\xff\xe0foto"
DADOS = {"codigo": "00010001", "cliente": "BAR DO ZÉ / ../ME", "rota": "RMB-6G37 - Motorista 723",
         "dia": "2026-12-28", "tirada_em": "2026-12-29T18:41:05.123Z"}


def cifrar(publica, dados=DADOS, jpeg=JPEG):
    segredo, iv = AESGCM.generate_key(256), os.urandom(12)
    texto = json.dumps(dados).encode()
    partes = {"segredo": publica.encrypt(segredo, rf.OAEP), "iv": iv,
              "conteudo": AESGCM(segredo).encrypt(iv, len(texto).to_bytes(4, "big") + texto + jpeg, None)}
    return {k: {"bytesValue": base64.b64encode(v).decode()} for k, v in partes.items()}


class TestFotos(unittest.TestCase):
    """SharePoint e Firestore de mentira, na memoria."""

    @classmethod
    def setUpClass(cls):
        cls.chave = rf.rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.publica = cls.chave.public_key()

    def test_nome_e_conteudo(self):
        caminho, jpeg = rf.abrir_foto(self.chave, cifrar(self.publica))
        self.assertEqual(caminho, "3674/GERAL/FOTOS/Dezembro 2026/29-12-2026/00010001 BAR DO ZÉ ME - Motorista 723 - 15h41m05 - Fechado.jpg")
        caminho, _ = rf.abrir_foto(self.chave, cifrar(self.publica, {**DADOS, "situacao": "devolucao", "rota": "ABC-1234 - ../x"}))
        self.assertTrue(caminho.endswith("/00010001 BAR DO ZÉ ME - Sem motorista - 15h41m05 - Devolução.jpg"))
        self.assertEqual(jpeg, JPEG)

    def test_foto_vai_para_a_pasta_da_revenda(self):
        for pasta, codigo in (("", "3674"), ("guarai", "3675"), ("araguatins", "2737")):
            caminho, _ = rf.abrir_foto(self.chave, cifrar(self.publica, {**DADOS, "revenda": pasta}))
            self.assertTrue(caminho.startswith(codigo + "/GERAL/FOTOS/"), caminho)
        with self.assertRaises(ValueError):
            rf.abrir_foto(self.chave, cifrar(self.publica, {**DADOS, "revenda": "../x"}))

    def test_foto_na_virada_do_mes_vai_para_o_dia_local(self):
        dados = {**DADOS, "tirada_em": "2027-01-01T02:30:00Z"}  # 23h30 de 31/12 em Araguaina
        self.assertIn("/Dezembro 2026/31-12-2026/", rf.abrir_foto(self.chave, cifrar(self.publica, dados))[0])
        dados["tirada_em"] = "2027-03-01T12:00:00Z"
        self.assertIn("/Março 2027/01-03-2027/", rf.abrir_foto(self.chave, cifrar(self.publica, dados))[0])

    def test_recusa_o_que_nao_e_foto(self):
        outra = rf.rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
        for campos in ({}, {"segredo": {"stringValue": "x"}}, cifrar(outra), cifrar(self.publica, jpeg=b"<html>"),
                       cifrar(self.publica, {**DADOS, "codigo": "../1"}), cifrar(self.publica, {**DADOS, "rota": None}),
                       cifrar(self.publica, {**DADOS, "situacao": "x"}), cifrar(self.publica, {**DADOS, "situacao": []}),
                       cifrar(self.publica, []), cifrar(self.publica, {**DADOS, "tirada_em": 5})):
            with self.assertRaises(ValueError):
                rf.abrir_foto(self.chave, campos)

    def test_execucao(self):
        gravados, banco = {}, []
        falhar = [False]

        def ler(t, b, caminho):
            if caminho not in gravados:
                raise ArquivoNaoEncontrado()
            return gravados[caminho]

        def gravar(t, b, caminho, conteudo):
            if falhar[0]:
                raise SharePointError("fora do ar")
            gravados[caminho] = conteudo

        with tempfile.TemporaryDirectory() as d, mock.patch("builtins.print"), \
                mock.patch.dict("os.environ", SP_LISTA_CONFIRMACOES="x"), mock.patch.multiple(
                    rf, CHAVE_PUBLICA=os.path.join(d, "c.json"), obter_token=lambda: "t", ler_da_biblioteca=ler,
                    gravar_na_biblioteca=gravar, buscar_fotos=lambda: banco[:rf.POR_VEZ], entrar_no_banco=lambda: {},
                    apagar=lambda doc, entrada: banco.remove(doc)):
            rf.main()
            with open(rf.CHAVE_PUBLICA) as f:
                primeira = f.read()
            publica = rf.serialization.load_der_public_key(base64.b64decode(json.loads(primeira)["chave"]))
            banco += [{"name": "a", "fields": cifrar(publica)}, {"name": "b", "fields": {}}]
            falhar[0] = True
            with self.assertRaises(SystemExit):
                rf.main()
            self.assertEqual(len(banco), 2)  # nada se perde se o SharePoint falhar
            falhar[0] = False
            rf.main()
            self.assertEqual((banco, len(gravados)), ([], 2))
            with open(rf.CHAVE_PUBLICA) as f:
                self.assertEqual(f.read(), primeira)  # a chave nao muda


if __name__ == "__main__":
    unittest.main()
