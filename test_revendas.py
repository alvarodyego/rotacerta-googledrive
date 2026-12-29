import os
import re
import tempfile
import unittest
from datetime import date, datetime
from unittest import mock

import publicar_pedidos as pp
import route_optimizer
from revendas import ARAGUAINA, GUARAI, OUTRAS, POR_CODIGO
from test_publicar_pedidos import CLIENTES, pedidos

AGORA = datetime(2026, 12, 28, 20, tzinfo=pp.BRASILIA)


class TestRevendas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = tmp.name
        for alvo in (mock.patch.object(route_optimizer.urllib.request, "urlopen", side_effect=OSError),
                     mock.patch.object(pp, "INICIO", date(2026, 12, 1))):
            alvo.start()
            self.addCleanup(alvo.stop)

    def gerar(self, revenda):
        pasta = os.path.join(self.docs, revenda.pasta)
        pp.atualizar([pedidos()], CLIENTES, pasta, {}, AGORA, -7.2, -48.2, revenda=revenda)
        paginas = {}
        for raiz, _, nomes in os.walk(pasta):
            for n in nomes:
                if n.endswith(".html"):
                    caminho = os.path.join(raiz, n)
                    with open(caminho, encoding="utf-8") as f:
                        paginas[caminho] = f.read()
        return paginas

    def test_pastas_sao_as_mesmas_no_robo_e_nas_telas(self):
        for arquivo in ("acesso.js", "app.js", "sw.js"):
            with open(os.path.join("docs", arquivo), encoding="utf-8") as f:
                texto = f.read()
            for r in OUTRAS:
                self.assertIn(r.pasta, texto, arquivo)
                self.assertTrue(os.path.isfile(f"docs/{r.pasta}/manifest.webmanifest"))
        self.assertEqual(len(POR_CODIGO), 3)

    def test_marcacoes_nao_se_misturam(self):
        self.assertEqual(ARAGUAINA.dia_banco("2026-12-28"), "2026-12-28")
        for texto in self.gerar(GUARAI).values():
            self.assertIn("2026-12-28_3675", texto)
            self.assertNotIn("doc(DATA_ISO", texto)
            self.assertNotIn("'==', DATA_ISO", texto)
            self.assertNotIn("'==', '2026-12-28')", texto)

    def test_enderecos_das_paginas_existem(self):
        for revenda in (ARAGUAINA, GUARAI):
            for caminho, texto in self.gerar(revenda).items():
                for link in re.findall(r'(?:href|src)="([^"#:+]+)"', texto):
                    alvo = os.path.normpath(os.path.join(os.path.dirname(caminho), link))
                    rel = os.path.relpath(alvo, self.docs)
                    self.assertTrue(os.path.isfile(alvo) or os.path.isfile(os.path.join("docs", rel)),
                                    f"{caminho} -> {link}")

    def test_falha_de_uma_revenda_nao_segura_araguaina(self):
        def falha(token, revenda, *resto):
            if revenda is not ARAGUAINA:
                raise KeyError("x")
            resto[1]["feito"] = True
        estado = os.path.join(self.docs, "estado.json")
        with mock.patch.object(pp, "atualizar_revenda", falha), mock.patch.object(pp, "obter_token", return_value=""), \
                mock.patch.object(pp, "ler_lista", return_value=[]), mock.patch.object(pp, "ARQUIVO_ESTADO", estado), \
                mock.patch.dict(os.environ, {"ORIGEM_LAT": "-7", "ORIGEM_LON": "-48"}):
            pp.main()
        with open(estado, encoding="utf-8") as f:
            self.assertIn('"feito": true', f.read())


if __name__ == "__main__":
    unittest.main()
