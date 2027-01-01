"""
Grava no SharePoint a posicao de todos os veiculos, lida do rastreador (API da
Infleet):

  <revenda>/GERAL/LOCALIZACAO/<mmaaaa>/POSICOES <aaaa-mm-dd>.csv

Uma linha por veiculo a cada execucao do robo (perto de 10 minutos). O caminhao
em rota sai ligado ao romaneio e ao motorista pela PLACA, com todas as rotas que
ainda nao terminaram: ha' rota que leva 2 a 3 dias. Quem diz quais estao abertas
e' a coluna SituacaoRota que enviar_confirmacoes.py acabou de gravar. O veiculo
sem rota sai com DataRota, Romaneio e Motorista vazios (pedido da empresa em
29/12/2026: a gestao acompanha a frota inteira).

Posicao de caminhao e' dado sensivel: vai so' para a biblioteca restrita, nunca
para docs/, para o Firestore ou para o log, que sao publicos.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

from enviar_confirmacoes import DIAS_ROTA_ABERTA, EM_ANDAMENTO
from pedidos_parser import _placa
from publicar_pedidos import BRASILIA, REVENDA
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, gravar_na_biblioteca, ler_da_biblioteca, obter_token,
)

API = "https://api.infleet.com.br/v1/graphql"
POR_PAGINA = 100
CONSULTA = """query ($limite: Int, $pular: Int) {
  listVehicles(limit: $limite, offset: $pular) {
    plate
    location { latitude longitude fixTime speed ignition address valid }
  }
}"""
HORA_INICIO, HORA_FIM = 5, 22  # fora disso nao registra
COLUNAS = ("DataRota", "Revenda", "Romaneio", "Placa", "Motorista", "PosicaoEm", "Latitude",
           "Longitude", "VelocidadeKmH", "Ignicao", "Endereco", "Mapa")


class InfleetError(RuntimeError):
    pass


def consultar_infleet(chave: str, consulta: str, variaveis: dict) -> dict:
    corpo = json.dumps({"query": consulta, "variables": variaveis}).encode()
    req = urllib.request.Request(API, data=corpo, headers={
        "Authorization": "Bearer " + chave, "Content-Type": "application/json", "User-Agent": "rota-certa"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resposta = json.loads(r.read())
    except urllib.error.HTTPError as exc:
        raise InfleetError(f"HTTP {exc.code}") from None
    except (OSError, ValueError) as exc:
        raise InfleetError(type(exc).__name__) from None
    if resposta.get("errors"):
        # So' o codigo: a mensagem pode trazer dados e o log e' publico.
        codigo = (resposta["errors"][0].get("extensions") or {}).get("code", "sem codigo")
        raise InfleetError(f"consulta recusada ({codigo})")
    return resposta["data"]


def _pagina(chave: str, pular: int) -> list[dict]:
    return consultar_infleet(chave, CONSULTA, {"limite": POR_PAGINA, "pular": pular})["listVehicles"]


def ler_posicoes(chave: str) -> dict[str, dict]:
    """Placa -> ultima posicao valida."""
    posicoes, pular = {}, 0
    while True:
        veiculos = _pagina(chave, pular)
        for v in veiculos:
            local = v.get("location")
            if v.get("plate") and local and local.get("valid"):
                posicoes[_placa(v["plate"])] = local
        if len(veiculos) < POR_PAGINA:
            return posicoes
        pular += POR_PAGINA


def rotas_em_andamento(textos: list[str]) -> dict[str, list[dict]]:
    """Placa -> rotas ainda nao terminadas, da mais antiga para a mais nova."""
    rotas: dict[tuple[str, str], dict] = {}
    for texto in textos:
        for l in csv.DictReader(io.StringIO(texto), delimiter=";"):
            if l.get("SituacaoRota") == EM_ANDAMENTO:
                rotas.setdefault((l["DataRota"], l["Romaneio"]), l)
    por_placa: dict[str, list[dict]] = {}
    for _, l in sorted(rotas.items()):
        por_placa.setdefault(_placa(l["Placa"]), []).append(l)
    return por_placa


def _juntar(rotas: list[dict], coluna: str) -> str:
    return " / ".join(dict.fromkeys(r[coluna] for r in rotas if r[coluna]))


def montar_linhas(rotas: dict[str, list[dict]], posicoes: dict[str, dict], hoje: date) -> list[dict]:
    linhas = []
    for placa, p in sorted(posicoes.items()):
        lista = rotas.get(placa, [])
        quando = datetime.fromisoformat(p["fixTime"].replace("Z", "+00:00"))
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        quando = quando.astimezone(BRASILIA)
        if quando.date() != hoje:
            continue  # rastreador sem sinal: a posicao e' de outro dia
        lat, lon = float(p["latitude"]), float(p["longitude"])
        linhas.append(dict(zip(COLUNAS, (
            _juntar(lista, "DataRota"), REVENDA if lista else "", _juntar(lista, "Romaneio"), placa,
            _juntar(lista, "Motorista"),
            f"{quando:%Y-%m-%d %H:%M:%S}", f"{lat:.6f}", f"{lon:.6f}", str(round(float(p.get("speed") or 0))),
            {True: "Ligada", False: "Desligada"}.get(p.get("ignition"), ""),
            " ".join(str(p.get("address") or "").split()).lstrip("=+-@"),
            f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"))))
    return linhas


def juntar(anterior: bytes, novas: list[dict]) -> tuple[bytes, int]:
    """Arquivo do dia com as posicoes que ainda nao estavam nele, e quantas."""
    linhas = list(csv.DictReader(io.StringIO(anterior.decode("utf-8-sig")), delimiter=";"))
    ja = {(l["Placa"], l["PosicaoEm"]) for l in linhas}
    ineditas = [l for l in novas if (l["Placa"], l["PosicaoEm"]) not in ja]
    saida = io.StringIO()
    tabela = csv.DictWriter(saida, COLUNAS, delimiter=";", lineterminator="\r\n", extrasaction="ignore")
    tabela.writeheader()
    tabela.writerows(linhas + ineditas)
    return saida.getvalue().encode("utf-8-sig"), len(ineditas)


def main() -> None:
    chave = os.environ.get("INFLEET_TOKEN", "").strip()
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not chave or not biblioteca:
        print("Localizacao dos caminhoes desligada (falta INFLEET_TOKEN ou SP_LISTA_CONFIRMACOES).")
        return
    agora = datetime.now(BRASILIA)
    hoje = agora.date()
    if not HORA_INICIO <= agora.hour < HORA_FIM:
        print("Fora do horario de registro da localizacao.")
        return
    try:
        token = obter_token()
        textos = []
        # O mes anterior ainda pode ter rota na rua na virada do mes.
        for mes in sorted({f"{d:%m%Y}" for d in (hoje, hoje - timedelta(days=DIAS_ROTA_ABERTA))}):
            try:
                textos.append(ler_da_biblioteca(token, biblioteca, f"{REVENDA}/GERAL/ENTREGAS {mes}.csv").decode("utf-8-sig"))
            except ArquivoNaoEncontrado:
                continue
        rotas = rotas_em_andamento(textos)
        linhas = montar_linhas(rotas, ler_posicoes(chave), hoje)
        novas = 0
        if linhas:
            destino = f"{REVENDA}/GERAL/LOCALIZACAO/{hoje:%m%Y}/POSICOES {hoje.isoformat()}.csv"
            try:
                anterior = ler_da_biblioteca(token, biblioteca, destino)
            except ArquivoNaoEncontrado:
                anterior = b""
            conteudo, novas = juntar(anterior, linhas)
            if novas:
                gravar_na_biblioteca(token, biblioteca, destino, conteudo)
    except (SharePointError, InfleetError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print(f"Localizacao: {len(rotas)} caminhoes em rota, {len(linhas)} veiculos com posicao de hoje, {novas} nova(s)")


if __name__ == "__main__":
    main()
