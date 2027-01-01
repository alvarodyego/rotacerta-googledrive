import json
import os
import re
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import enviar_rotas
import publicar_pedidos as pp
from revendas import ARAGUAINA, GUARAI
from test_publicar_pedidos import CLIENTES, pedidos

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
TELAS = ("index", "painel", "vendas", "analista", "admin")


class Publico(unittest.TestCase):
    """O que esta' em docs/ qualquer pessoa le."""

    def test_toda_tela_e_a_mesma_casca(self):
        with open(os.path.join(DOCS, "404.html"), encoding="utf-8") as f:
            casca = f.read()
        self.assertIn("porta.js", casca)
        for pasta in ("", "guarai", "araguatins"):
            for tela in TELAS:
                with open(os.path.join(DOCS, pasta, tela + ".html"), encoding="utf-8") as f:
                    self.assertEqual(f.read(), casca, f"{pasta}/{tela}")

    def test_nenhuma_pagina_de_rota_nem_dado_de_cliente(self):
        permitidas = {os.path.join(p, t + ".html") for p in ("", "guarai", "araguatins") for t in TELAS} | {"404.html", "senhas.html"}
        for pasta, _, nomes in os.walk(DOCS):
            for nome in nomes:
                caminho = os.path.relpath(os.path.join(pasta, nome), DOCS)
                if nome.endswith(".html"):
                    self.assertIn(caminho, permitidas)
                elif nome == "manifest.json":
                    with open(os.path.join(pasta, nome), encoding="utf-8") as f:
                        for dia in json.load(f):
                            self.assertEqual(set(dia), {"data", "data_br", "rotas", "gerado_em"})
                if nome.endswith((".html", ".js", ".json")):
                    with open(os.path.join(pasta, nome), encoding="utf-8") as f:
                        self.assertNotRegex(f.read(), r"const (PARADAS|ROTAS) = \[")


class Enviar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = tmp.name
        self.enviado = []
        p = mock.patch.object(enviar_rotas, "_chamar", lambda corpo, o_que: self.enviado.append(corpo))
        p.start()
        self.addCleanup(p.stop)

    def montar(self, revenda, estado=None):
        docs = os.path.join(self.pasta, revenda.pasta)
        os.makedirs(os.path.join(docs, "historico"), exist_ok=True)
        pp.atualizar([pedidos("720")], CLIENTES, docs, {} if estado is None else estado, datetime(2026, 12, 28, 20), -7.19, -48.2, revenda=revenda)

    def test_dia_primeiro_e_tela_inicial_por_ultimo(self):
        self.montar(ARAGUAINA)
        n = enviar_rotas.enviar(self.pasta, ARAGUAINA)
        self.assertEqual([c["grupo"] for c in self.enviado], ["historico/2026-12-28/", ""])
        self.assertEqual(n, sum(len(c["paginas"]) for c in self.enviado))
        rota = next(p for p in self.enviado[0]["paginas"] if "rota" in p)
        self.assertEqual(rota["caminho"], "historico/2026-12-28/rotas/ABC-1D23-Motorista-720.html")
        self.assertEqual((rota["rota"]["placa"], rota["rota"]["motorista"]), ("ABC-1D23", "720"))

    def test_lista_dividida_remonta_igual(self):
        self.montar(GUARAI)
        enviar_rotas.enviar(self.pasta, GUARAI)
        lista = self.enviado[0]["paginas"][0]
        self.assertEqual((lista["caminho"], lista["dia_banco"]), ("guarai/historico/2026-12-28/index.html", "2026-12-28_3675"))
        # O aviso da gestao e as rotas nao ficam na parte comum a todos.
        self.assertNotIn("BAR 2", lista["conteudo"])
        self.assertNotIn("Motorista 720", lista["conteudo"])
        self.assertIn("BAR 2", lista["partes"]["avisos"])
        inteira = lista["conteudo"].replace("<!--AVISOS-->", lista["partes"]["avisos"]).replace(
            "<!--ITENS-->", "\n    ".join(i["html"] for i in lista["partes"]["itens"]))
        with open(os.path.join(self.pasta, "guarai/historico/2026-12-28/index.html"), encoding="utf-8") as f:
            self.assertEqual(inteira, f.read())

    def test_pagina_que_nao_bate_nao_vai(self):
        self.montar(ARAGUAINA)
        os.remove(os.path.join(self.pasta, "historico/2026-12-28/rotas/ABC-1D23-Motorista-720.html"))
        with self.assertRaises(enviar_rotas.PaginaInesperada):
            enviar_rotas.enviar(self.pasta, ARAGUAINA)

    def rodar_robo(self, docs, estado):
        with mock.patch.multiple(pp, consultar=lambda t, c: "v1", baixar=lambda t, c: (
                (CLIENTES if "CLIENTES" in c else pedidos("720")).encode("latin-1"), "")):
            pp.atualizar_revenda("t", GUARAI, docs, self.pasta, estado, datetime(2026, 12, 28, 20, tzinfo=pp.BRASILIA), (-7.19, -48.2), {})

    def test_robo_so_mexe_na_lista_de_dias_e_so_depois_de_entregar(self):
        with tempfile.TemporaryDirectory() as docs:
            estado = {}
            with mock.patch.object(enviar_rotas, "_chamar", side_effect=pp.SharePointError("fora")), self.assertRaises(pp.SharePointError):
                self.rodar_robo(docs, estado)
            self.assertEqual((estado, os.listdir(docs)), ({}, []))  # a proxima execucao tenta de novo
            self.rodar_robo(docs, estado)
            self.assertEqual(estado["inicial"], "2026-12-28")
            self.assertEqual([n for _, _, ns in os.walk(docs) for n in ns], ["manifest.json"])


class RegrasIguais(unittest.TestCase):
    def test_servico_e_tela_usam_as_mesmas_regras(self):
        aqui = os.path.dirname(DOCS)
        with open(os.path.join(DOCS, "acesso.js"), encoding="utf-8") as f, open(os.path.join(aqui, "supabase/rotas/index.ts"), encoding="utf-8") as g:
            tela, servico = f.read(), g.read()
        for nome in ("PLACA_DO_CODIGO", "REVENDA_DO_SUPERVISOR"):
            valores = [re.search(nome + r"(?:: [^=]+)? = (\{.*?\});", t)[1] for t in (tela, servico)]
            self.assertEqual(*valores)


if __name__ == "__main__":
    unittest.main()
