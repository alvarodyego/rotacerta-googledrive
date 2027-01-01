import io
import unittest
import urllib.error
import urllib.request
from unittest import mock

import sharepoint_client as sp

REQ = urllib.request.Request("https://exemplo/x")


def http(codigo, corpo=b"{}", **cab):
    return urllib.error.HTTPError("u", codigo, "", {k.replace("_", "-"): v for k, v in cab.items()}, io.BytesIO(corpo))


class TestAbrir(unittest.TestCase):
    def abrir(self, *respostas):
        self.esperas = []
        with mock.patch.object(urllib.request, "urlopen", side_effect=[
                io.BytesIO(r) if isinstance(r, bytes) else r for r in respostas]) as self.rede, \
                mock.patch.object(sp.time, "sleep", self.esperas.append):
            return sp._abrir(REQ, "Teste")

    def test_falha_passageira_tenta_de_novo(self):
        self.assertEqual(self.abrir(TimeoutError(), http(503), b"ok"), b"ok")
        self.assertEqual(self.abrir(ConnectionResetError(), b"ok"), b"ok")
        self.assertEqual(self.abrir(http(429, Retry_After="20"), b"ok"), b"ok")
        self.assertEqual(self.esperas, [20])

    def test_queda_que_nao_passa_vira_erro_tratado(self):
        with self.assertRaisesRegex(sp.SharePointError, "Teste: TimeoutError"):
            self.abrir(*[TimeoutError()] * 3)

    def test_erro_de_verdade_nao_repete(self):
        with self.assertRaises(sp.ArquivoNaoEncontrado):
            self.abrir(http(404, b'{"error": {"code": "itemNotFound"}}'))
        with self.assertRaisesRegex(sp.SharePointError, "HTTP 403"):
            self.abrir(http(403))
        self.assertEqual(self.rede.call_count, 1)


if __name__ == "__main__":
    unittest.main()
