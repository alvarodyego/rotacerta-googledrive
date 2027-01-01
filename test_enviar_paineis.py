import json
import os
import tempfile
import unittest
from unittest import mock

import enviar_paineis
from enviar_paineis import enviar, rotas_do_dia
from revendas import ARAGUAINA, GUARAI
from sharepoint_client import ArquivoNaoEncontrado

ROTA = {"id": "77", "pagina": "AAA-1A11-Motorista-720", "rotulo": "AAA-1A11 - Motorista 720", "veiculo": "AAA-1A11",
        "motorista_numero": "720", "paradas": [{"seq": 1, "codigo": "0100-0001", "cliente": "BAR <\\/b>; X", "lat": -7.1, "lon": -48.2}]}


def montar(docs, pasta, dias, inicial, banco=""):
    base = os.path.join(docs, pasta)
    os.makedirs(os.path.join(base, "historico"))
    texto = json.dumps([ROTA]).replace("\\\\/", "\\/")
    for dia in dias:
        d = os.path.join(base, "historico", dia)
        os.makedirs(os.path.join(d, "rotas"))
        linha = f"const DIA_BANCO = '{dia}{banco}';\n" if banco else ""
        with open(os.path.join(d, "painel.html"), "w") as f:
            f.write(f"const ROTAS = {texto};\nconst DATA_ISO = '{dia}';\n{linha}const ORIGEM_GERAL = {{\"lat\": -7, \"lon\": -48}};\n")
        with open(os.path.join(d, "index.html"), "w") as f:
            f.write('<ul class="lista-rotas">\n <li>uma</li>\n</ul>')
        with open(os.path.join(d, "rotas", ROTA["pagina"] + ".html"), "w") as f:
            f.write('const PARADAS = [{"codigo": "0100-0001", "endereco": "Rua A, 1"}];\n')
    with open(os.path.join(base, "painel.html"), "w") as f:
        f.write(f"const DATA_ISO = '{inicial}';\n")
    with open(os.path.join(base, "historico", "manifest.json"), "w") as f:
        json.dump([{"data": d, "data_br": d, "rotas": 1, "gerado_em": "x"} for d in dias], f)


class EnviarPaineis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = tmp.name
        self.nuvem, self.ordem = {}, []

        def ler(token, biblioteca, caminho):
            if caminho not in self.nuvem:
                raise ArquivoNaoEncontrado("nada")
            return self.nuvem[caminho]

        def gravar(token, biblioteca, caminho, conteudo):
            self.nuvem[caminho] = conteudo
            self.ordem.append(caminho)
        for nome, falso in (("ler_da_biblioteca", ler), ("gravar_na_biblioteca", gravar)):
            p = mock.patch.object(enviar_paineis, nome, falso)
            p.start()
            self.addCleanup(p.stop)

    def test_dia_antigo_sem_dia_banco_nem_exclusao(self):
        montar(self.docs, "", ["2026-07-06"], "2026-07-06")
        d = rotas_do_dia(self.docs, "2026-07-06")
        self.assertEqual(d["dia_banco"], "2026-07-06")
        self.assertEqual(d["rotas"][0]["exclusao"], ROTA["pagina"])
        self.assertEqual(d["lista"], "<li>uma</li>")
        self.assertEqual(d["enderecos"][ROTA["pagina"]], {"0100-0001": "Rua A, 1"})

    def test_so_grava_o_que_mudou_e_o_indice_por_ultimo(self):
        montar(self.docs, "", ["2027-01-02", "2026-12-31"], "2026-12-31")
        self.assertEqual(enviar("t", "b", ARAGUAINA, self.docs), (2, 2))
        self.assertEqual(self.ordem[-1], "3674/GERAL/ROTAS/DIAS.json")
        self.ordem.clear()
        self.assertEqual(enviar("t", "b", ARAGUAINA, self.docs), (0, 2))
        self.assertEqual(self.ordem, [])
        # A tela inicial vira a do dia novo as 17h, sem mudar rota nenhuma.
        with open(os.path.join(self.docs, "painel.html"), "w") as f:
            f.write("const DATA_ISO = '2027-01-02';\n")
        self.assertEqual(enviar("t", "b", ARAGUAINA, self.docs), (0, 2))
        self.assertEqual(self.ordem, ["3674/GERAL/ROTAS/DIAS.json"])
        self.assertEqual(json.loads(self.nuvem[self.ordem[0]])["inicial"], "2027-01-02")

    def test_outra_revenda_usa_a_propria_pasta(self):
        montar(self.docs, "guarai", ["2026-12-31"], "2026-12-31", "_3675")
        enviar("t", "b", GUARAI, self.docs)
        d = json.loads(self.nuvem["3675/GERAL/ROTAS/2026-12-31.json"])
        self.assertEqual(d["dia_banco"], "2026-12-31_3675")
        self.assertEqual(json.loads(self.nuvem["3675/GERAL/ROTAS/DIAS.json"])["motorista_min"], GUARAI.motorista_min)

    def test_nada_de_posicao_de_caminhao(self):
        montar(self.docs, "", ["2026-12-31"], "2026-12-31")
        enviar("t", "b", ARAGUAINA, self.docs)
        self.assertFalse(any("LOCALIZACAO" in c for c in self.nuvem))

    def test_erro_de_uma_revenda_nao_para_as_outras_nem_mostra_dado(self):
        montar(self.docs, "guarai", ["2026-12-31"], "2026-12-31", "_3675")
        with mock.patch.object(enviar_paineis, "DOCS", self.docs), mock.patch.object(enviar_paineis, "obter_token", lambda: "t"), \
                mock.patch.dict(os.environ, {"SP_LISTA_CONFIRMACOES": "b"}), mock.patch("builtins.print") as saida, \
                mock.patch.object(enviar, "__defaults__", (self.docs,)):
            self.assertEqual(enviar_paineis.main(), 1)
        self.assertIn("3675/GERAL/ROTAS/DIAS.json", self.nuvem)
        self.assertNotIn("BAR", str(saida.call_args_list))


if __name__ == "__main__":
    unittest.main()
