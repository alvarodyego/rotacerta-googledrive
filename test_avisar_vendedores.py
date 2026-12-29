import io
import json
import os
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

import avisar_vendedores as av

AGORA = datetime(2026, 12, 30, 15, 0, tzinfo=timezone.utc)
FONES = "\ufeffVendedor;Nome;Telefone;Receber\n101;Ana;(63) 99999-0001;Sim\n102;Beto;5563999990002;sim\n103;Caio;63999990003;Não\n104;Duda;123;Sim\n"
CHAVES = {"WHATSAPP_TOKEN": "t", "WHATSAPP_NUMERO_ID": "9"}


def linha(cliente="00010001", vendedor="101", pedido="000000001234", situacao="Entregue", minutos=10, **k):
    return {"DataRota": "2026-12-30", "Vendedor": vendedor, "CodigoCliente": cliente,
            "Cliente": "BAR  DO\nZE", "Pedido": pedido, "NotaFiscal": "555", "Situacao": situacao,
            "MarcadoEm": (AGORA - timedelta(minutes=minutos)).isoformat(), **k}


class TestAvisar(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, CHAVES)
        p.start()
        self.addCleanup(p.stop)
        self.saidas, self.estado = [], {"avisados": {}}

    def rodar(self, linhas, agora=AGORA, enviar=None):
        def grava(tel, valores, *_):
            self.saidas.append((tel, valores))
        # Passa por JSON, como sera' guardado.
        self.estado = json.loads(json.dumps(self.estado))
        return av.avisar(linhas, FONES, self.estado, agora, enviar=enviar or grava)

    def test_um_aviso_por_cliente_e_texto(self):
        self.rodar([linha(), linha(pedido="000000001235", NotaFiscal="555, 556")])
        self.assertEqual(self.saidas, [("5563999990001", [
            "BAR DO ZE", "ENTREGUE", "11:50 de 30/12", "1234, 1235", "555, 556"])])

    def test_nao_repete_mas_avisa_correcao(self):
        self.rodar([linha()])
        self.rodar([linha()])
        self.assertEqual(len(self.saidas), 1)
        self.rodar([linha(situacao="Devolução")])
        self.assertEqual([s[1][1] for s in self.saidas], ["ENTREGUE", "DEVOLUÇÃO"])
        self.rodar([linha()])
        self.assertEqual(len(self.saidas), 3)

    def test_o_que_nao_avisa(self):
        r = self.rodar([linha("1", situacao="Voltar depois / Fechado"), linha("2", minutos=1),
                        linha("3", minutos=60 * 7), linha("4", MarcadoEm=""), linha("5", minutos=-30),
                        linha("6", situacao="Sem marcação"),
                        linha("7", vendedor="103"), linha("8", vendedor="104"), linha("9", vendedor="999")])
        self.assertEqual(self.saidas, [])
        self.assertIn("3 sem telefone", r)

    def test_desligado_sem_chave(self):
        with mock.patch.dict(os.environ, {"WHATSAPP_TOKEN": ""}):
            self.assertIn("desligados", self.rodar([linha()]))
        self.assertEqual(self.saidas, [])

    def test_ao_ligar_nao_avisa_o_que_ja_estava_marcado(self):
        self.estado = {}
        self.assertIn("ligados agora", self.rodar([linha("1")]))
        self.rodar([linha("1"), linha("2")])
        self.assertEqual(len(self.saidas), 1)

    def test_so_devolucao(self):
        with mock.patch.dict(os.environ, {"WHATSAPP_SITUACOES": "Devolução"}):
            self.rodar([linha("1"), linha("2", situacao="Devolução")])
        self.assertEqual(len(self.saidas), 1)
        with mock.patch.dict(os.environ, {"WHATSAPP_SITUACOES": "devolucao"}):
            self.assertIn("desconhecida", self.rodar([linha("3")]))

    def test_limites(self):
        muitas = [linha(str(i)) for i in range(1, 700)]
        for esperado in (150, 300, 450, 500, 500):
            self.assertIn("LIMITE", self.rodar(muitas))
            self.assertEqual(len(self.saidas), esperado)
        amanha = AGORA + timedelta(days=1)
        nova = linha("9999", MarcadoEm=(amanha - timedelta(minutes=5)).isoformat())
        self.rodar([nova], amanha)
        self.assertEqual(len(self.saidas), 501)

    def test_falhas(self):
        def erro(parar):
            def f(*_):
                self.saidas.append(1)
                raise av.EnvioError("HTTP 400", parar)
            return f
        self.assertIn("interrompido", self.rodar([linha("1"), linha("2")], enviar=erro(True)))
        self.assertEqual(len(self.saidas), 1)
        self.rodar([linha("1"), linha("2")], enviar=erro(False))
        self.assertEqual(len(self.saidas), 3)
        self.rodar([linha("1"), linha("2")])  # telefone ruim nao e' insistido
        self.assertEqual(len(self.saidas), 3)

    def test_envio_http(self):
        with mock.patch.object(av.urllib.request, "urlopen") as u:
            av.enviar("5563999990001", ["a", "b", "c", "d", "e"], "t", "9")
        req = u.call_args[0][0]
        corpo = json.loads(req.data)
        self.assertTrue(req.full_url.endswith("/9/messages"))
        self.assertEqual(len(corpo["template"]["components"][0]["parameters"]), av.TEXTO_MODELO.count("{{"))
        for codigo, parar in ((131026, False), (190, True)):
            resp = io.BytesIO(json.dumps({"error": {"code": codigo, "message": "5563999990001"}}).encode())
            with mock.patch.object(av.urllib.request, "urlopen",
                                   side_effect=urllib.error.HTTPError("", 400, "", {}, resp)):
                with self.assertRaises(av.EnvioError) as e:
                    av.enviar("5563999990001", [], "t", "9")
            self.assertEqual(e.exception.parar, parar)
            self.assertNotIn("5563", str(e.exception))


class TestExecucao(unittest.TestCase):
    """SharePoint de mentira, na memoria."""

    def test_liga_avisa_e_nao_repete(self):
        agora = datetime.now(timezone.utc)
        arq = {av.TELEFONES: "Vendedor;Nome;Telefone;Receber\r\n101;José;63999990001;Sim\r\n".encode("cp1252")}

        def ler(_, __, caminho):
            if caminho not in arq:
                raise av.ArquivoNaoEncontrado(caminho)
            return arq[caminho]

        def marcar(*clientes):
            mes = agora.astimezone(av.BRASILIA).strftime("%m%Y")
            ls = [linha(c, MarcadoEm=(agora - timedelta(minutes=5)).isoformat(), Cliente="BAR") for c in clientes]
            arq[f"3674/GERAL/ENTREGAS {mes}.csv"] = "\r\n".join(
                [";".join(ls[0])] + [";".join(l.values()) for l in ls]).encode("utf-8-sig")

        with mock.patch.dict(os.environ, {**CHAVES, "SP_LISTA_CONFIRMACOES": "b"}), \
                mock.patch.object(av, "obter_token", return_value="t"), \
                mock.patch.object(av, "ler_da_biblioteca", ler), \
                mock.patch.object(av, "gravar_na_biblioteca", lambda _, __, c, b: arq.__setitem__(c, b)), \
                mock.patch.object(av.urllib.request, "urlopen") as rede, mock.patch("builtins.print"):
            marcar("1")
            av.main()
            self.assertEqual(rede.call_count, 0)
            marcar("1", "2")
            rede.side_effect = OSError
            self.assertRaises(SystemExit, av.main)
            rede.side_effect = None
            av.main()  # nova tentativa do que falhou
            av.main()
        self.assertEqual(rede.call_count, 2)

    def test_desligado_nao_acessa_nada(self):
        with mock.patch.dict(os.environ, {"WHATSAPP_TOKEN": ""}), mock.patch.object(av, "obter_token") as t, \
                mock.patch("builtins.print"):
            av.main()
        t.assert_not_called()


if __name__ == "__main__":
    unittest.main()
