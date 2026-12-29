"""
Avisa o vendedor pelo WhatsApp quando o motorista marca Entregue ou Devolucao.

Le o arquivo GERAL que enviar_confirmacoes.py acabou de gravar na biblioteca
restrita do SharePoint (uma linha por pedido) e envia UMA mensagem por cliente,
mesmo com varios pedidos. Roda sempre, mesmo sem confirmacao nova: e' assim que
um envio que falhou tem nova tentativa. Na mesma biblioteca ficam a lista de
telefones (TELEFONES) e o que ja' foi avisado (ESTADO).

Por que o envio e' do robo, e nao do celular do motorista: a pagina das rotas
e' publica, e a chave do WhatsApp e os telefones ficariam a' vista de todos.

DESLIGADO enquanto WHATSAPP_TOKEN e WHATSAPP_NUMERO_ID nao existirem.
Cada mensagem entregue e' cobrada pela Meta; por isso ha' limite por execucao
e por dia. O log e' publico: so' totais, nunca nome, telefone ou cliente.

Variaveis de ambiente:
  WHATSAPP_TOKEN       -- chave permanente da conta da empresa (Secret).
  WHATSAPP_NUMERO_ID   -- identificacao do numero que envia (Secret).
  WHATSAPP_SITUACOES   -- opcional; ex.: "Devolução" para avisar so' devolucao.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from publicar_pedidos import DIAS_MES_ANTERIOR, REVENDA
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, gravar_na_biblioteca, ler_da_biblioteca, obter_token,
)

TELEFONES = "TELEFONES VENDEDORES.csv"
ESTADO = "avisos-whatsapp.json"
API = "https://graph.facebook.com/v26.0"
MODELO = "aviso_entrega_vendedor"
IDIOMA = "pt_BR"
# Texto a cadastrar na Meta com o nome acima, categoria Utilidade.
TEXTO_MODELO = (
    "Rota Certa, OG Distribuidora: o cliente {{1}} foi marcado como {{2}} às {{3}}. "
    "Pedido: {{4}}. Nota fiscal: {{5}}. Aviso automático, não precisa responder."
)
SITUACOES = ("Entregue", "Devolução")
BRASILIA = timezone(timedelta(hours=-3))
# Tempo para o motorista corrigir um toque errado antes de avisar.
ESPERA = timedelta(minutes=2)
# Marcacao mais velha que isto nao gera aviso: se o robo parar, ninguem recebe
# uma enxurrada de avisos atrasados quando ele voltar.
VALIDADE = timedelta(hours=6)
# As marcacoes vem de uma pagina sem senha: os limites seguram o custo se
# alguem marcar paradas por brincadeira. O dia mais cheio teve 371 paradas.
MAX_POR_EXECUCAO = 150
MAX_POR_DIA = 500
TIMEOUT = 30


class EnvioError(RuntimeError):
    def __init__(self, mensagem: str, parar: bool):
        super().__init__(mensagem)
        self.parar = parar  # problema da conta, nao deste telefone


def ler_telefones(texto: str) -> dict[str, str]:
    """CSV Vendedor;Nome;Telefone;Receber. So' entra quem tem "Sim" em
    Receber: a Meta exige que a pessoa tenha concordado."""
    linhas = csv.DictReader(texto.lstrip("\ufeff").splitlines(), delimiter=";")
    if not {"Vendedor", "Telefone", "Receber"} <= set(linhas.fieldnames or ()):
        raise ValueError("Telefones: faltam as colunas Vendedor, Telefone ou Receber.")
    telefones = {}
    for l in linhas:
        numero = _telefone(l["Telefone"] or "")
        if numero and (l["Receber"] or "").strip().lower() == "sim":
            telefones[_codigo(l["Vendedor"] or "")] = numero
    telefones.pop("", None)
    return telefones


def _codigo(texto: str) -> str:
    return re.sub(r"\D", "", texto).lstrip("0")


def _telefone(texto: str) -> str:
    """Celular com DDD, com ou sem 55. Devolve "" se nao parecer valido."""
    n = re.sub(r"\D", "", texto).lstrip("0")
    if len(n) == 11:
        n = "55" + n
    return n if re.fullmatch(r"55[1-9]{2}9\d{8}", n) else ""


def _instante(texto: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(texto.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _chave(*partes: str) -> str:
    return hashlib.sha256("|".join(partes).encode()).hexdigest()[:20]


def _limpo(texto: str) -> str:
    # A Meta recusa quebra de linha, tabulacao e varios espacos no parametro.
    return re.sub(r"\s+", " ", texto).strip()[:200]


def montar_avisos(linhas: list[dict], agora: datetime, situacoes=SITUACOES) -> list[dict]:
    """Um aviso por dia + vendedor + cliente, dos mais antigos aos mais novos."""
    avisos: dict[tuple, dict] = {}
    for l in linhas:
        marcado = _instante(l.get("MarcadoEm") or "")
        if l["Situacao"] not in situacoes or marcado is None:
            continue
        if not ESPERA <= agora - marcado <= VALIDADE:
            continue
        vendedor = _codigo(l["Vendedor"])
        parada = (l["DataRota"], vendedor, l["CodigoCliente"])
        a = avisos.setdefault(parada, {
            "parada": _chave(*parada), "situacao": l["Situacao"], "vendedor": vendedor,
            "cliente": l["Cliente"], "marcado": marcado, "pedidos": [], "notas": [],
        })
        for lista, valor in (("pedidos", l["Pedido"].lstrip("0")), ("notas", l["NotaFiscal"])):
            for v in filter(None, (x.strip() for x in valor.split(","))):
                if v not in a[lista]:
                    a[lista].append(v)
    return sorted(avisos.values(), key=lambda a: a["marcado"])


def parametros(aviso: dict) -> list[str]:
    return [
        _limpo(aviso["cliente"]) or "não informado",
        aviso["situacao"].upper(),
        aviso["marcado"].astimezone(BRASILIA).strftime("%H:%M de %d/%m"),
        _limpo(", ".join(aviso["pedidos"])) or "não informado",
        _limpo(", ".join(aviso["notas"])) or "não informada",
    ]


def enviar(telefone: str, valores: list[str], token: str, numero_id: str) -> None:
    corpo = {
        "messaging_product": "whatsapp", "recipient_type": "individual", "to": telefone,
        "type": "template",
        "template": {
            "name": MODELO, "language": {"code": IDIOMA},
            "components": [{"type": "body",
                            "parameters": [{"type": "text", "text": v} for v in valores]}],
        },
    }
    req = urllib.request.Request(
        f"{API}/{numero_id}/messages", data=json.dumps(corpo).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            r.read()
    except urllib.error.HTTPError as exc:
        try:
            codigo = json.loads(exc.read())["error"]["code"]
        except (ValueError, KeyError, TypeError):
            codigo = "?"
        # So' o codigo: o texto do erro pode trazer o telefone.
        # Estes codigos sao do destinatario; qualquer outro vale para todos.
        do_destinatario = codigo in (131021, 131026, 131030, 131047, 131049, 131050)
        raise EnvioError(f"HTTP {exc.code}, codigo {codigo}", parar=not do_destinatario) from None
    except OSError:
        # Sem resposta nao da' para saber se saiu.
        raise EnvioError("sem resposta da Meta", parar=True) from None


def avisar(linhas: list[dict], texto_telefones: str, estado: dict, agora: datetime,
           salvar=lambda: None, enviar=enviar) -> str:
    """Envia o que falta e devolve um resumo so' com totais.

    `estado` (dict simples, em JSON) guarda o que ja' foi avisado; quem chama
    guarda entre as execucoes, fora deste repositorio, que e' publico. `salvar` e' chamado depois de cada tentativa,
    para uma queda no meio nao repetir mensagens cobradas."""
    token = os.environ.get("WHATSAPP_TOKEN", "").strip()
    numero_id = os.environ.get("WHATSAPP_NUMERO_ID", "").strip()
    if not token or not numero_id:
        return "Avisos no WhatsApp desligados."
    escolhidas = [s.strip() for s in os.environ.get("WHATSAPP_SITUACOES", "").split(",") if s.strip()]
    if set(escolhidas) - set(SITUACOES):
        return "Avisos no WhatsApp: WHATSAPP_SITUACOES tem situacao desconhecida; nada enviado."
    telefones = ler_telefones(texto_telefones)
    primeira_vez = "avisados" not in estado

    hoje = agora.astimezone(BRASILIA).date().isoformat()
    corte = (agora - timedelta(days=3)).isoformat()
    # parada -> [ultima situacao avisada, quando]
    avisados = estado["avisados"] = {
        k: v for k, v in estado.get("avisados", {}).items() if v[1] > corte}
    if estado.get("dia") != hoje:
        estado["dia"], estado["enviadas"] = hoje, 0

    if primeira_vez:
        # Ao ligar, o que ja' estava marcado conta como avisado.
        for aviso in montar_avisos(linhas, agora):
            avisados[aviso["parada"]] = [aviso["situacao"], agora.isoformat()]
        salvar()
        return "Avisos no WhatsApp: ligados agora; valem para as proximas marcacoes."

    enviadas = sem_telefone = falhas = 0
    limite = parou = ""
    for aviso in montar_avisos(linhas, agora, escolhidas or SITUACOES):
        # Mesma situacao: ja' sabe. Situacao trocada: avisa de novo (correcao).
        if avisados.get(aviso["parada"], [""])[0] == aviso["situacao"]:
            continue
        telefone = telefones.get(aviso["vendedor"])
        if not telefone:
            sem_telefone += 1
            continue
        if enviadas >= MAX_POR_EXECUCAO or estado["enviadas"] >= MAX_POR_DIA:
            limite = "; LIMITE atingido, ha' avisos parados"
            break
        try:
            enviar(telefone, parametros(aviso), token, numero_id)
        except EnvioError as exc:
            falhas += 1
            if exc.parar:
                parou = f"; envio interrompido ({exc})"
                break
            # Telefone com problema: nao insiste a cada execucao.
        else:
            enviadas += 1
            estado["enviadas"] += 1
        avisados[aviso["parada"]] = [aviso["situacao"], agora.isoformat()]
        salvar()
    return (f"Avisos no WhatsApp: {enviadas} aceitos pela Meta, {sem_telefone} sem telefone, "
            f"{falhas} com falha{limite}{parou}")


def _texto_csv(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252")  # salvo pelo Excel


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not (biblioteca and os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_NUMERO_ID")):
        print("Avisos no WhatsApp desligados.")
        return
    agora = datetime.now(timezone.utc)
    hoje = agora.astimezone(BRASILIA).date()
    meses = [hoje]
    if hoje.day <= DIAS_MES_ANTERIOR:
        meses.append(hoje.replace(day=1) - timedelta(days=1))
    try:
        token = obter_token()
        try:
            estado = json.loads(ler_da_biblioteca(token, biblioteca, ESTADO))
        except ArquivoNaoEncontrado:
            estado = {}
        try:
            telefones = _texto_csv(ler_da_biblioteca(token, biblioteca, TELEFONES))
        except ArquivoNaoEncontrado:
            sys.exit(f"NAO DEU CERTO: falta {TELEFONES} na biblioteca.")
        linhas = []
        for m in meses:
            try:
                geral = ler_da_biblioteca(token, biblioteca, f"{REVENDA}/GERAL/ENTREGAS {m:%m%Y}.csv")
            except ArquivoNaoEncontrado:
                continue
            linhas += csv.DictReader(_texto_csv(geral).splitlines(), delimiter=";")
        resumo = avisar(linhas, telefones, estado, agora, salvar=lambda: gravar_na_biblioteca(
            token, biblioteca, ESTADO, json.dumps(estado).encode()))
    except (SharePointError, ValueError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print(resumo)
    if "interrompido" in resumo or "LIMITE" in resumo:
        sys.exit(1)  # deixa a execucao vermelha no GitHub


if __name__ == "__main__":
    main()
