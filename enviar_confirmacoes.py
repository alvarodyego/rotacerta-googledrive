"""
Grava na biblioteca "Confirmacoes de Entrega" do SharePoint o que os motoristas
marcam no aplicativo (Entregue, Devolucao, Voltar depois / Fechado).

  <revenda>/<vendedor>/ENTREGAS <mmaaaa>.csv  -- so' os pedidos daquele vendedor
  <revenda>/GERAL/ENTREGAS <mmaaaa>.csv       -- todos, para a gestao e o BI

Vale para as tres revendas: Araguaina primeiro, e problema em Guarai ou
Araguatins so' avisa, sem parar o resto.

A separacao em pastas existe para cada vendedor so' ter acesso a' dele. Uma
linha por pedido. O motorista marca por cliente, entao a marcacao vale para
todos os pedidos do cliente naquele dia.

O Firestore gratuito tem limite diario de leituras, dividido com o aplicativo
dos motoristas. Por isso o robo guarda as marcacoes ja' lidas em
CONTROLE (na propria biblioteca, um por revenda) e so' rele os ultimos dias quando ha' novidade.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import csv
import functools
import hashlib
import io
import json
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from typing import Callable

from pedidos_parser import Carga, PedidosError, dias_com_pedido, ler_acertos, ler_clientes, montar_cargas, separar_ignoradas
from publicar_pedidos import BASE, BRASILIA, REVENDA, arquivos_de_pedidos
from revendas import ARAGUAINA, OUTRAS, Revenda
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, _abrir, baixar, consultar, gravar_na_biblioteca,
    ler_da_biblioteca, obter_token,
)
from site_generator import FIREBASE_CONFIG, FIRESTORE_COLECAO_FIM, FIRESTORE_COLECAO_STATUS
from trocas_de_rota import aplicar_trocas, consultar_ajustes, ler_trocas, saiu_da_rota

DIAS_MARCAVEIS = 17  # o banco so' aceita marcar e desmarcar ate' 16 dias depois da rota
DIAS_CONFERENCIA = 7  # relidos uma vez por dia, mesmo sem sinal de mudanca
DIAS_TROCA = 7  # trocas de motorista e placa relidas a cada execucao; as mais antigas ficam no CONTROLE
DIAS_ROTA_ABERTA = 5  # a rota pode levar 2 ou 3 dias, mais o fim de semana; depois disso deixa de contar como aberta
DIAS_ACERTO = 15  # do mes seguinte em que o acerto do mes anterior ainda pode chegar
FORMATO = 6  # mudar quando mudarem as colunas, para regravar tudo
CONTROLE = "controle-do-robo.json"  # o de Araguaina; o das outras leva o codigo no nome
SITUACOES = {"entregue": "Entregue", "devolucao": "Devolução", "fechado": "Voltar depois / Fechado"}
SEM_MARCACAO = "Sem marcação"
# Em 01/01/2027 as paradas ate' 30/12/2026 foram marcadas Entregue em lote, na
# implantacao: nao foi o motorista, e nao vale mais que o acerto.
LOTE = "(carga inicial "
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


def contar_marcacoes(dia: date, revenda: Revenda = ARAGUAINA) -> int:
    """Quantas marcacoes o dia tem (custa uma leitura so'). E' o que mostra que o
    motorista desmarcou: o registro some, e nao fica horario nenhum."""
    consulta = {"structuredAggregationQuery": {"aggregations": [{"alias": "n", "count": {}}], "structuredQuery": {
        "from": [{"collectionId": FIRESTORE_COLECAO_STATUS}], "where": _do_dia(dia, revenda)}}}
    req = urllib.request.Request(FIRESTORE.replace(":runQuery", ":runAggregationQuery"), data=json.dumps(consulta).encode(),
                                 headers={"Content-Type": "application/json"})
    return int(json.loads(_abrir(req, "Contar marcacoes"))[0]["result"]["aggregateFields"]["n"]["integerValue"])


def _do_dia(dia: date, revenda: Revenda = ARAGUAINA) -> dict:
    return {"fieldFilter": {"field": {"fieldPath": "data"}, "op": "EQUAL",
                            "value": {"stringValue": revenda.dia_banco(dia.isoformat())}}}


def _por_dia(docs: list[dict]) -> dict[str, dict[str, list[str]]]:
    """Dia -> codigo -> [situacao, horario UTC]; sem horario = marcado em lote.
    O codigo e' o do cliente ou, se ele esta' em duas cargas do dia, romaneio-cliente."""
    marcacoes: dict[str, dict[str, list[str]]] = {}
    for doc in docs:
        campos = doc.get("fields", {})
        codigo = campos.get("codigo", {}).get("stringValue", "")
        situacao = SITUACOES.get(campos.get("status", {}).get("stringValue", ""))
        # O banco e' aberto: registro fora do padrao nao pode parar o envio.
        if situacao and codigo:
            quando = campos.get("atualizado_em", {}).get("timestampValue") or doc["updateTime"]
            dia = campos.get("data", {}).get("stringValue", "")
            marcacoes.setdefault(dia, {})[codigo] = [
                situacao, "" if LOTE in campos.get("rotulo", {}).get("stringValue", "") else quando[:19] + "Z"]
    return marcacoes


def ler_marcacoes(dia: date, revenda: Revenda = ARAGUAINA) -> dict[str, list[str]]:
    """Tudo o que esta' marcado na rota de um dia."""
    return _por_dia(_consultar_marcacoes({"where": _do_dia(dia, revenda)})).get(revenda.dia_banco(dia.isoformat()), {})


def dias_com_novidade(desde: str) -> set[str]:
    """Dias de rota que tiveram marcacao de "desde" em diante, das tres
    revendas, como estao no banco (ver Revenda.dia_banco)."""
    inicio = datetime.fromisoformat(desde[:19]) - timedelta(minutes=10)  # folga entre os relogios
    return set(_por_dia(_consultar_marcacoes({"where": {"fieldFilter": {
        "field": {"fieldPath": "atualizado_em"}, "op": "GREATER_THAN_OR_EQUAL",
        "value": {"timestampValue": f"{inicio:%Y-%m-%dT%H:%M:%SZ}"}}}})))


def ler_finalizadas(dias: list[date], revenda: Revenda = ARAGUAINA) -> dict[str, list[str]]:
    """Dia -> romaneios que o motorista finalizou no aplicativo. A rota
    reaberta pelo controlador volta a contar como aberta."""
    finalizadas: dict[str, list[str]] = {}
    no_banco = {revenda.dia_banco(d.isoformat()): d.isoformat() for d in dias}
    # Lista de dias, e nao "a partir de": o dia das outras revendas tem sufixo
    # e gastaria leituras a' toa.
    for doc in _consultar_marcacoes({"where": {"fieldFilter": {
            "field": {"fieldPath": "data"}, "op": "IN",
            "value": {"arrayValue": {"values": [{"stringValue": d} for d in no_banco]}}}}},
            FIRESTORE_COLECAO_FIM):
        campos = doc.get("fields", {})
        dia, rota = (campos.get(c, {}).get("stringValue", "") for c in ("data", "rota"))
        if dia in no_banco and rota and "timestampValue" not in campos.get("reaberta_em", {}):
            finalizadas.setdefault(no_banco[dia], []).append(rota)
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
                  hoje: date | None = None, revenda: str = REVENDA) -> list[dict]:
    """Situacao e MarcadoEm sao do motorista; DataAcerto e Acerto, do financeiro.
    O Entregue marcado em lote vai sem horario, e o acerto manda nele.
    EmRota diz se o pedido esta' no app do motorista: fica "Não" na placa que nao
    sai (ver separar_ignoradas) e no que o administrativo tirou da rota no painel.
    SituacaoRota e' da rota inteira (ver situacao_da_rota); vazia fora de rota.
    Motorista e Placa ja' saem com a troca feita no painel do supervisor.
    Latitude e Longitude sao do cadastro do cliente, para o mapa da aba
    Caminhoes; vazias quando o cadastro nao tem."""
    hoje = hoje or datetime.now(BRASILIA).date()
    em_rota = {(r, e.codigo_cliente) for r, c in separar_ignoradas(cargas)[0].items()
               for e in c.entregas + c.sem_coordenada if not saiu_da_rota(trocas or {}, r, e.codigo_cliente)}
    linhas = []
    for _, c in sorted(aplicar_trocas(cargas, trocas or {}).items()):
        inicio = len(linhas)
        for e in c.entregas + c.sem_coordenada:
            situacao, quando = (marcacoes.get(f"{c.romaneio}-{e.codigo_cliente}") or marcacoes.get(e.codigo_cliente)
                                or (SEM_MARCACAO, ""))
            lugar = ("", "") if e in c.sem_coordenada else (e.latitude, e.longitude)
            for pedido in c.pedidos[e.codigo_cliente]:
                acertado_em, acerto = (acertos or {}).get(pedido, ("", ""))
                do_lote = situacao != SEM_MARCACAO and not quando
                linhas.append(dict(zip(COLUNAS, (
                    dia.isoformat(), revenda, c.romaneio, c.placa, c.motorista,
                    c.vendedores[pedido].lstrip("0"), e.codigo_cliente, e.cliente, pedido,
                    ", ".join(c.notas.get(pedido, [])), acerto if do_lote and acerto else situacao, quando,
                    acertado_em, acerto,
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
        grupos.setdefault(f"{l['Revenda']}/GERAL/{nome}", []).append(l)
        # Vendedor fora do padrao fica so' no GERAL.
        if l["Vendedor"].isdigit():
            grupos.setdefault(f"{l['Revenda']}/{l['Vendedor']}/{nome}", []).append(l)
    arquivos = {}
    for caminho, itens in grupos.items():
        saida = io.StringIO()
        tabela = csv.DictWriter(saida, COLUNAS, delimiter=";", lineterminator="\r\n")
        tabela.writeheader()
        tabela.writerows(itens)
        arquivos[caminho] = saida.getvalue().encode("utf-8-sig")
    return arquivos


def caminho_do_controle(revenda: Revenda) -> str:
    return f"controle-do-robo {revenda.codigo}.json" if revenda.pasta else CONTROLE


def enviar_revenda(token: str, biblioteca: str, revenda: Revenda, hoje: date, ultima: str,
                   ajustes: list[dict], novidades: Callable[[str], set[str]]) -> str:
    """Grava o que mudou em uma revenda e devolve o resumo. "ultima", "ajustes"
    e "novidades" vem do banco uma vez so' e valem para as tres."""
    try:
        controle = json.loads(ler_da_biblioteca(token, biblioteca, caminho_do_controle(revenda)))
    except ArquivoNaoEncontrado:
        controle = {"marcacoes": {}, "arquivos": {}}

    base = f"{BASE}/Base Clientes/CLIENTES {revenda.codigo}.CSV"
    versoes = {base: consultar(token, base)}
    for caminho in arquivos_de_pedidos(hoje, DIAS_ACERTO, revenda.codigo):
        try:
            versoes[caminho] = consultar(token, caminho)
        except ArquivoNaoEncontrado:
            continue
    limite = (hoje - timedelta(days=DIAS_TROCA)).isoformat()
    trocas = {d: t for d, t in controle.get("trocas", {}).items() if d < limite}
    trocas.update(ler_trocas(date.fromisoformat(limite), revenda, ajustes))
    dias_abertos = [hoje - timedelta(days=n) for n in range(DIAS_ROTA_ABERTA + 1)]
    finalizadas = {d: f for d, f in controle.get("finalizadas", {}).items() if d < dias_abertos[-1].isoformat()}
    finalizadas.update(ler_finalizadas(dias_abertos, revenda))
    dias = [hoje - timedelta(days=n) for n in range(DIAS_MARCAVEIS + 1)]
    with ThreadPoolExecutor(6) as fila:  # uma de cada vez, as tres revendas levavam mais de um minuto
        contagens = dict(zip((d.isoformat() for d in dias), fila.map(lambda d: contar_marcacoes(d, revenda), dias)))
    agora = {"versoes": versoes, "ultima": ultima, "trocas": trocas, "finalizadas": finalizadas,
             "contagens": contagens, "conferido": hoje.isoformat(), "formato": FORMATO}
    if all(controle.get(k) == v for k, v in agora.items()):
        return "nenhuma confirmacao nova."

    textos = [baixar(token, c)[0].decode("latin-1") for c in versoes if c != base]
    clientes = ler_clientes(baixar(token, base)[0].decode("latin-1"))
    antes = controle.get("contagens", {})
    reler = {d for d, n in contagens.items() if antes.get(d) != n}
    if controle.get("conferido") != hoje.isoformat():
        reler |= {(hoje - timedelta(days=n)).isoformat() for n in range(DIAS_CONFERENCIA)}
    novos = novidades(controle["ultima"]) if controle.get("ultima", ultima) != ultima else set()
    marcacoes, linhas = {}, []
    for texto in textos:
        acertos = ler_acertos(texto)
        for dia in sorted(dias_com_pedido(texto)):
            iso = dia.isoformat()
            if (iso not in controle["marcacoes"] or iso in reler or revenda.dia_banco(iso) in novos
                    or controle.get("formato") != FORMATO):
                marcacoes[iso] = ler_marcacoes(dia, revenda) if dia <= hoje else {}
            else:
                marcacoes[iso] = controle["marcacoes"][iso]
            # Placa ignorada entra: o pedido existe e o vendedor vai procurar.
            linhas += linhas_do_dia(dia, montar_cargas(texto, clientes, dia), marcacoes[iso], acertos,
                                   trocas.get(iso), finalizadas.get(iso), hoje, revenda.codigo)

    gravados = 0
    assinaturas = {}
    for caminho, conteudo in montar_arquivos(linhas).items():
        assinaturas[caminho] = hashlib.sha256(conteudo).hexdigest()
        if controle["arquivos"].get(caminho) != assinaturas[caminho]:
            gravar_na_biblioteca(token, biblioteca, caminho, conteudo)
            gravados += 1
    # Por ultimo: se algo falhar antes, a proxima execucao refaz tudo.
    gravar_na_biblioteca(token, biblioteca, caminho_do_controle(revenda), json.dumps(
        {**agora, "marcacoes": marcacoes, "arquivos": assinaturas}, ensure_ascii=False).encode())
    acertados = sum(bool(l["DataAcerto"]) for l in linhas)
    marcados = sum(l["Situacao"] != SEM_MARCACAO for l in linhas)
    return (f"{len(linhas)} pedidos no periodo, {marcados} marcados, "
            f"{acertados} com acerto, {gravados} arquivo(s) gravado(s)")


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("Envio das confirmacoes ainda nao liberado (falta SP_LISTA_CONFIRMACOES).")
        return
    hoje = datetime.now(BRASILIA).date()
    try:
        token = obter_token()
        do_banco = (ultima_marcacao(), consultar_ajustes(hoje - timedelta(days=DIAS_TROCA)), functools.cache(dias_com_novidade))
    except SharePointError as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    falha = ""
    for revenda in (ARAGUAINA, *OUTRAS):
        try:
            print(f"Confirmacoes, {revenda.nome}: {enviar_revenda(token, biblioteca, revenda, hoje, *do_banco)}")
        except Exception as exc:  # noqa: BLE001
            # So' o tipo dos erros inesperados: o log e' publico.
            texto = str(exc) if isinstance(exc, (SharePointError, PedidosError)) else type(exc).__name__
            if revenda is ARAGUAINA:
                falha = texto
            else:
                print(f"::warning::Confirmacoes de {revenda.nome} nao gravadas: {texto}")
    if falha:
        sys.exit(f"NAO DEU CERTO: {falha}")


if __name__ == "__main__":
    main()
