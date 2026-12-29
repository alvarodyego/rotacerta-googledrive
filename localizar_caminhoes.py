"""
Grava no SharePoint a posicao dos caminhoes que estao em rota, lida do
rastreador (API da Infleet):

  <revenda>/GERAL/LOCALIZACAO/<mmaaaa>/POSICOES <aaaa-mm-dd>.csv

Uma linha por caminhao a cada execucao do robo (perto de 10 minutos), ligada ao
romaneio e ao motorista pela PLACA dos Pedidos. Caminhao sem rota no dia nao e'
registrado, para acompanhar a entrega e nao o uso do veiculo fora dela.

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

from pedidos_parser import (
    Carga, PedidosError, _placa, dias_com_pedido, montar_cargas, separar_ignoradas,
)
from publicar_pedidos import BRASILIA, REVENDA, arquivos_de_pedidos
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, baixar, gravar_na_biblioteca, ler_da_biblioteca, obter_token,
)
from trocas_de_rota import Trocas, aplicar_trocas, ler_trocas

API = "https://api.infleet.com.br/v1/graphql"
POR_PAGINA = 100
CONSULTA = """query ($limite: Int, $pular: Int) {
  listVehicles(limit: $limite, offset: $pular) {
    plate
    location { latitude longitude fixTime speed ignition address valid }
  }
}"""
HORA_INICIO, HORA_FIM = 5, 22  # fora disso nao registra
DIAS_ROTA = 4  # a rota de sexta ou sabado ainda vale na segunda
COLUNAS = ("DataRota", "Revenda", "Romaneio", "Placa", "Motorista", "PosicaoEm", "Latitude",
           "Longitude", "VelocidadeKmH", "Ignicao", "Endereco", "Mapa")


class InfleetError(RuntimeError):
    pass


def _pagina(chave: str, pular: int) -> list[dict]:
    corpo = json.dumps({"query": CONSULTA, "variables": {"limite": POR_PAGINA, "pular": pular}}).encode()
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
    return resposta["data"]["listVehicles"]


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


def rota_em_andamento(textos: list[str], hoje: date,
                      trocas: Trocas | None = None) -> tuple[date | None, dict[str, list[Carga]]]:
    """Placa -> cargas que estao na rua hoje. A carga de um dia e' entregue no
    dia seguinte: vale a do ultimo dia com pedido ANTES de hoje. Placa e
    motorista ja' saem com a troca feita no painel do supervisor."""
    dias = {d: t for t in textos for d in dias_com_pedido(t) if hoje - timedelta(days=DIAS_ROTA) <= d < hoje}
    for dia in sorted(dias, reverse=True):
        # Sem a base de clientes: aqui so' interessam placa, motorista e romaneio.
        validas, _ = separar_ignoradas(montar_cargas(dias[dia], {}, dia))
        if validas:
            por_placa: dict[str, list[Carga]] = {}
            validas = aplicar_trocas(validas, (trocas or {}).get(dia.isoformat(), {}))
            for _, c in sorted(validas.items()):
                por_placa.setdefault(c.placa, []).append(c)
            return dia, por_placa
    return None, {}


def montar_linhas(dia: date, cargas: dict[str, list[Carga]], posicoes: dict[str, dict], hoje: date) -> list[dict]:
    linhas = []
    for placa, lista in sorted(cargas.items()):
        p = posicoes.get(placa)
        if not p:
            continue
        quando = datetime.fromisoformat(p["fixTime"].replace("Z", "+00:00"))
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        quando = quando.astimezone(BRASILIA)
        if quando.date() != hoje:
            continue  # rastreador sem sinal: a posicao e' de outro dia
        lat, lon = float(p["latitude"]), float(p["longitude"])
        linhas.append(dict(zip(COLUNAS, (
            dia.isoformat(), REVENDA, " / ".join(c.romaneio for c in lista), placa,
            " / ".join(dict.fromkeys(c.motorista for c in lista if c.motorista)),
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
        for caminho in arquivos_de_pedidos(hoje):
            try:
                textos.append(baixar(token, caminho)[0].decode("latin-1"))
            except ArquivoNaoEncontrado:
                continue
        dia, cargas = rota_em_andamento(textos, hoje, ler_trocas(hoje - timedelta(days=DIAS_ROTA)))
        if dia is None:
            print("Nenhuma rota em andamento.")
            return
        linhas = montar_linhas(dia, cargas, ler_posicoes(chave), hoje)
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
    except (SharePointError, PedidosError, InfleetError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print(f"Localizacao: {len(cargas)} caminhoes em rota, {len(linhas)} com posicao de hoje, {novas} nova(s)")


if __name__ == "__main__":
    main()
