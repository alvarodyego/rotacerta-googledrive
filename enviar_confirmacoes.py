"""
Grava na biblioteca "Confirmacoes de Entrega" do SharePoint o que os motoristas
marcam no aplicativo (Entregue, Devolucao, Voltar depois / Fechado).

  <revenda>/<vendedor>/ENTREGAS <mmaaaa>.csv  -- so' os pedidos daquele vendedor
  <revenda>/GERAL/ENTREGAS <mmaaaa>.csv       -- todos, para a gestao e o BI

A separacao em pastas existe para cada vendedor so' ter acesso a' dele. Uma
linha por pedido. O motorista marca por cliente, entao a marcacao vale para
todos os pedidos do cliente naquele dia.

O Firestore gratuito tem limite diario de leituras, dividido com o aplicativo
dos motoristas. Por isso o robo guarda as marcacoes ja' lidas em
CONTROLE (na propria biblioteca) e so' rele os ultimos dias quando ha' novidade.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sys
import urllib.request
from datetime import date, datetime, timedelta

from pedidos_parser import Carga, PedidosError, dias_com_pedido, ler_acertos, ler_clientes, montar_cargas, separar_ignoradas
from publicar_pedidos import BASE, BRASILIA, REVENDA, arquivos_de_pedidos
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, _abrir, baixar, consultar, gravar_na_biblioteca,
    ler_da_biblioteca, obter_token,
)
from site_generator import FIREBASE_CONFIG, FIRESTORE_COLECAO_FIM, FIRESTORE_COLECAO_STATUS
from trocas_de_rota import aplicar_trocas, ler_trocas

DIAS_RECENTES = 3    # relidos a cada novidade
DIAS_CONFERENCIA = 7  # relidos uma vez por dia
DIAS_TROCA = 7  # trocas de motorista e placa relidas a cada execucao; as mais antigas ficam no CONTROLE
DIAS_ROTA_ABERTA = 5  # a rota pode levar 2 ou 3 dias, mais o fim de semana; depois disso deixa de contar como aberta
DIAS_ACERTO = 15  # do mes seguinte em que o acerto do mes anterior ainda pode chegar
FORMATO = 5  # mudar quando mudarem as colunas, para regravar tudo
CONTROLE = "controle-do-robo.json"
SITUACOES = {"entregue": "Entregue", "devolucao": "Devolução", "fechado": "Voltar depois / Fechado"}
SEM_MARCACAO = "Sem marcação"
COLUNAS = ("DataRota", "Revenda", "Romaneio", "Placa", "Motorista", "Vendedor", "CodigoCliente",
           "Cliente", "Pedido", "NotaFiscal", "Situacao", "MarcadoEm", "DataAcerto", "Acerto", "EmRota", "SituacaoRota",
           "Latitude", "Longitude")
EM_ANDAMENTO = "Em andamento"
FIRESTORE = (f"https://firestore.googleapis.com/v1/projects/{FIREBASE_CONFIG['projectId']}"
             "/databases/(default)/documents:runQuery")


def _consultar_marcacoes(consulta: dict, colecao: str = FIRESTORE_COLECAO_STATUS) -> list[dict]:
    consulta = {"from": [{"collectionId": colecao}], **consulta}
    req = urllib.request.Request(FIRESTORE, data=json.dumps({"structuredQuery": consulta}).encode(),
                                 headers={"Content-Type": "application/json"})
    return [r["document"] for r in json.loads(_abrir(req, "Ler marcacoes do aplicativo")) if "document" in r]


def ultima_marcacao() -> str:
    """Horario da marcacao mais recente (custa uma leitura so')."""
    docs = _consultar_marcacoes({
        "orderBy": [{"field": {"fieldPath": "atualizado_em"}, "direction": "DESCENDING"}], "limit": 1})
    return docs[0]["updateTime"] if docs else ""


def _por_dia(docs: list[dict]) -> dict[str, dict[str, list[str]]]:
    """Dia -> codigo do cliente -> [situacao, horario UTC]."""
    marcacoes: dict[str, dict[str, list[str]]] = {}
    for doc in docs:
        campos = doc.get("fields", {})
        codigo = campos.get("codigo", {}).get("stringValue", "")
        situacao = SITUACOES.get(campos.get("status", {}).get("stringValue", ""))
        # O banco e' aberto: registro fora do padrao nao pode parar o envio.
        if situacao and codigo:
            quando = campos.get("atualizado_em", {}).get("timestampValue") or doc["updateTime"]
            dia = campos.get("data", {}).get("stringValue", "")
            marcacoes.setdefault(dia, {})[codigo] = [situacao, quando[:19] + "Z"]
    return marcacoes


def ler_marcacoes(dia: date) -> dict[str, list[str]]:
    """Tudo o que esta' marcado na rota de um dia."""
    iso = dia.isoformat()
    return _por_dia(_consultar_marcacoes({"where": {"fieldFilter": {
        "field": {"fieldPath": "data"}, "op": "EQUAL", "value": {"stringValue": iso}}}})).get(iso, {})


def ler_novas(desde: str) -> dict[str, dict[str, list[str]]]:
    """So' o que foi marcado de "desde" em diante, de qualquer dia: mostra na
    hora a entrega de uma rota de 3 a 5 dias atras sem reler o dia inteiro."""
    inicio = datetime.fromisoformat(desde[:19]) - timedelta(minutes=10)  # folga entre os relogios
    return _por_dia(_consultar_marcacoes({"where": {"fieldFilter": {
        "field": {"fieldPath": "atualizado_em"}, "op": "GREATER_THAN_OR_EQUAL",
        "value": {"timestampValue": f"{inicio:%Y-%m-%dT%H:%M:%SZ}"}}}}))


def ler_finalizadas(dias: list[date]) -> dict[str, list[str]]:
    """Dia -> romaneios que o motorista finalizou no aplicativo. A rota
    reaberta pelo controlador volta a contar como aberta."""
    finalizadas: dict[str, list[str]] = {}
    # Lista de dias, e nao "a partir de": o dia das outras revendas tem sufixo
    # e gastaria leituras a' toa.
    for doc in _consultar_marcacoes({"where": {"fieldFilter": {
            "field": {"fieldPath": "data"}, "op": "IN",
            "value": {"arrayValue": {"values": [{"stringValue": d.isoformat()} for d in dias]}}}}},
            FIRESTORE_COLECAO_FIM):
        campos = doc.get("fields", {})
        dia, rota = (campos.get(c, {}).get("stringValue", "") for c in ("data", "rota"))
        if dia and rota and "timestampValue" not in campos.get("reaberta_em", {}):
            finalizadas.setdefault(dia, []).append(rota)
    return {d: sorted(r) for d, r in finalizadas.items()}


def situacao_da_rota(dia: date, linhas: list[dict], finalizada: bool, hoje: date) -> str:
    """Em que pe' esta' a rota. Rota antiga nunca teve o "finalizar", e nem todo
    motorista marca: por isso tambem fecha quando cada pedido tem Entregue,
    Devolucao ou o acerto do financeiro."""
    if finalizada:
        return "Finalizada"
    if all(l["DataAcerto"] or l["Situacao"] in (SITUACOES["entregue"], SITUACOES["devolucao"]) for l in linhas):
        return "Concluída"
    if dia >= hoje:
        return "Programada"  # a carga de um dia sai para entrega no dia seguinte
    return EM_ANDAMENTO if dia >= hoje - timedelta(days=DIAS_ROTA_ABERTA) else "Sem conclusão"


def linhas_do_dia(dia: date, cargas: dict[str, Carga], marcacoes: dict[str, list[str]],
                  acertos: dict[str, tuple[str, str]] | None = None,
                  trocas: dict[str, list[str]] | None = None, finalizadas: list[str] | None = None,
                  hoje: date | None = None) -> list[dict]:
    """Situacao e MarcadoEm sao do motorista; DataAcerto e Acerto, do financeiro.
    EmRota diz se o pedido foi para o app do motorista (ver separar_ignoradas).
    SituacaoRota e' da rota inteira (ver situacao_da_rota); vazia fora de rota.
    Motorista e Placa ja' saem com a troca feita no painel do supervisor.
    Latitude e Longitude sao do cadastro do cliente, para o mapa da aba
    Caminhoes; vazias quando o cadastro nao tem."""
    hoje = hoje or datetime.now(BRASILIA).date()
    em_rota = {(r, e.codigo_cliente) for r, c in separar_ignoradas(cargas)[0].items()
               for e in c.entregas + c.sem_coordenada}
    linhas = []
    for _, c in sorted(aplicar_trocas(cargas, trocas or {}).items()):
        inicio = len(linhas)
        for e in c.entregas + c.sem_coordenada:
            situacao, quando = marcacoes.get(e.codigo_cliente, (SEM_MARCACAO, ""))
            lugar = ("", "") if e in c.sem_coordenada else (e.latitude, e.longitude)
            for pedido in c.pedidos[e.codigo_cliente]:
                linhas.append(dict(zip(COLUNAS, (
                    dia.isoformat(), REVENDA, c.romaneio, c.placa, c.motorista,
                    c.vendedores[pedido].lstrip("0"), e.codigo_cliente, e.cliente, pedido,
                    ", ".join(c.notas.get(pedido, [])), situacao, quando,
                    *(acertos or {}).get(pedido, ("", "")),
                    "Sim" if (c.romaneio, e.codigo_cliente) in em_rota else "Não", "", *lugar))))
        da_rota = [l for l in linhas[inicio:] if l["EmRota"] == "Sim"]
        if da_rota:
            situacao = situacao_da_rota(dia, da_rota, c.romaneio in (finalizadas or []), hoje)
            for l in da_rota:
                l["SituacaoRota"] = situacao
    return linhas


def montar_arquivos(linhas: list[dict]) -> dict[str, bytes]:
    """Caminho na biblioteca -> conteudo. Cada linha vai para o GERAL e para a
    pasta do vendedor do pedido, e para nenhuma outra."""
    grupos: dict[str, list[dict]] = {}
    for l in linhas:
        ano, mes, _ = l["DataRota"].split("-")
        nome = f"ENTREGAS {mes}{ano}.csv"
        grupos.setdefault(f"{REVENDA}/GERAL/{nome}", []).append(l)
        # Vendedor fora do padrao fica so' no GERAL.
        if l["Vendedor"].isdigit():
            grupos.setdefault(f"{REVENDA}/{l['Vendedor']}/{nome}", []).append(l)
    arquivos = {}
    for caminho, itens in grupos.items():
        saida = io.StringIO()
        tabela = csv.DictWriter(saida, COLUNAS, delimiter=";", lineterminator="\r\n")
        tabela.writeheader()
        tabela.writerows(itens)
        arquivos[caminho] = saida.getvalue().encode("utf-8-sig")
    return arquivos


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("Envio das confirmacoes ainda nao liberado (falta SP_LISTA_CONFIRMACOES).")
        return
    hoje = datetime.now(BRASILIA).date()
    try:
        token = obter_token()
        try:
            controle = json.loads(ler_da_biblioteca(token, biblioteca, CONTROLE))
        except ArquivoNaoEncontrado:
            controle = {"marcacoes": {}, "arquivos": {}}

        base = f"{BASE}/Base Clientes/CLIENTES {REVENDA}.CSV"
        versoes = {base: consultar(token, base)}
        for caminho in arquivos_de_pedidos(hoje, DIAS_ACERTO):
            try:
                versoes[caminho] = consultar(token, caminho)
            except ArquivoNaoEncontrado:
                continue
        ultima = ultima_marcacao()
        limite = (hoje - timedelta(days=DIAS_TROCA)).isoformat()
        trocas = {d: t for d, t in controle.get("trocas", {}).items() if d < limite}
        trocas.update(ler_trocas(date.fromisoformat(limite)))
        dias_abertos = [hoje - timedelta(days=n) for n in range(DIAS_ROTA_ABERTA + 1)]
        finalizadas = {d: f for d, f in controle.get("finalizadas", {}).items() if d < dias_abertos[-1].isoformat()}
        finalizadas.update(ler_finalizadas(dias_abertos))
        agora = {"versoes": versoes, "ultima": ultima, "trocas": trocas, "finalizadas": finalizadas,
                 "conferido": hoje.isoformat(), "formato": FORMATO}
        if all(controle.get(k) == v for k, v in agora.items()):
            print("Nenhuma confirmacao nova.")
            return

        textos = [baixar(token, c)[0].decode("latin-1") for c in versoes if c != base]
        clientes = ler_clientes(baixar(token, base)[0].decode("latin-1"))
        reler = DIAS_RECENTES if controle.get("conferido") == hoje.isoformat() else DIAS_CONFERENCIA
        limite = (hoje - timedelta(days=reler)).isoformat()
        novas = ler_novas(controle["ultima"]) if controle.get("ultima", ultima) != ultima else {}
        marcacoes, linhas = {}, []
        for texto in textos:
            acertos = ler_acertos(texto)
            for dia in sorted(dias_com_pedido(texto)):
                iso = dia.isoformat()
                if iso not in controle["marcacoes"] or iso > limite:
                    marcacoes[iso] = ler_marcacoes(dia) if dia <= hoje else {}
                else:
                    marcacoes[iso] = {**controle["marcacoes"][iso], **novas.get(iso, {})}
                # Placa ignorada entra: o pedido existe e o vendedor vai procurar.
                linhas += linhas_do_dia(dia, montar_cargas(texto, clientes, dia), marcacoes[iso], acertos,
                                       trocas.get(iso), finalizadas.get(iso), hoje)

        gravados = 0
        assinaturas = {}
        for caminho, conteudo in montar_arquivos(linhas).items():
            assinaturas[caminho] = hashlib.sha256(conteudo).hexdigest()
            if controle["arquivos"].get(caminho) != assinaturas[caminho]:
                gravar_na_biblioteca(token, biblioteca, caminho, conteudo)
                gravados += 1
        # Por ultimo: se algo falhar antes, a proxima execucao refaz tudo.
        gravar_na_biblioteca(token, biblioteca, CONTROLE, json.dumps(
            {**agora, "marcacoes": marcacoes, "arquivos": assinaturas}, ensure_ascii=False).encode())
    except (SharePointError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    acertados = sum(bool(l["DataAcerto"]) for l in linhas)
    marcados = sum(l["Situacao"] != SEM_MARCACAO for l in linhas)
    print(f"Confirmacoes: {len(linhas)} pedidos no periodo, {marcados} marcados, "
          f"{acertados} com acerto, {gravados} arquivo(s) gravado(s)")


if __name__ == "__main__":
    main()
