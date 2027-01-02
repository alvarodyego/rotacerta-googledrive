"""
Grava no SharePoint quanto tempo cada caminhao em rota ficou parado, e onde:

  <revenda>/GERAL/LOCALIZACAO/PARADAS/PARADAS <mmaaaa>.csv               -- uma linha por parada
  <revenda>/GERAL/LOCALIZACAO/PARADAS/RELATORIO MOTORISTAS <mmaaaa>.xlsx -- para analisar os motoristas

O trajeto do dia vem do historico do rastreador (Infleet), que e' mais fino que
as posicoes de 10 em 10 minutos. Se o historico falhar, valem essas posicoes
(POSICOES <dia>.csv) e a margem da parada sai maior.

Quem dirige o que no dia sai do POSICOES, gravado por localizar_caminhoes.py; os
clientes de cada rota, do ENTREGAS, gravado por enviar_confirmacoes.py.

A pasta LOCALIZACAO e' lida so' pelos gestores. Posicao, nome e endereco de
cliente nunca vao para docs/, para o Firestore nem para o log, que sao publicos.
A planilha vai tambem para o servico "relatorio" (supabase/relatorio), que so' a
entrega a quem entrou no painel como adm ou controlador.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import os
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from math import cos, hypot, radians
from statistics import median

from enviar_confirmacoes import DIAS_ACERTO, DIAS_ROTA_ABERTA
from localizar_caminhoes import HORA_FIM, HORA_INICIO, POR_PAGINA, InfleetError, consultar_infleet
from pedidos_parser import PedidosError, _placa, ler_clientes
from publicar_pedidos import BASE, BRASILIA, REVENDA
from relatorio_motoristas import montar_relatorio
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, _abrir, baixar, gravar_na_biblioteca, identidade_do_github,
    ler_da_biblioteca, obter_token,
)

INICIO = date(2026, 12, 30)  # primeiro dia com as posicoes do dia inteiro
# As rotas ate' 30/12/2026 foram marcadas Entregue em lote, na implantacao: a
# marcacao delas nao diz nada do motorista e fica fora do relatorio.
ENTREGAS_DESDE = date(2026, 12, 31)
DIAS_ATRAS = 10      # ate' quanto volta para fechar um dia que ficou faltando
INTERVALO_MIN = 55   # o robo roda de 10 em 10; isto refaz uma vez por hora
NO_CLIENTE_M = 150   # o mesmo de docs/caminhoes.js
MESMO_LUGAR_M = 120  # o mesmo da ponte (Supabase)
NA_BASE_M = 300
VELOCIDADE_PARADO = 5
JUNTAR_MIN = 5       # manobra no mesmo lugar nao corta a parada em duas
MINIMO_CLIENTE_MIN = 3  # menos que isso e' semaforo ou passagem
MINIMO_FORA_MIN = 10
BORDA_MAX_MIN = 5    # quanto, no maximo, se estima antes da primeira e depois da ultima leitura

VERSAO = 6  # mudar quando mudar o calculo, para refazer os dias ja' fechados

PASTA = f"{REVENDA}/GERAL/LOCALIZACAO"
CONTROLE = f"{PASTA}/PARADAS/controle.json"
SERVICO = "https://nehrokxgytzigccwmtru.supabase.co/functions/v1/relatorio?forceFunctionRegion=sa-east-1"
PUBLICO = "rota-certa-banco"
CLIENTE, FORA, NA_BASE, PONTA = "No cliente", "Fora dos clientes", "Na distribuidora", "Noite, início ou fim do dia"
COLUNAS = ("Data", "DataRota", "Revenda", "Romaneio", "Placa", "Motorista", "Tipo", "CodigoCliente", "Cliente",
           "Endereco", "Chegada", "Saida", "Minutos", "MargemMin", "ClientesJunto", "Observacao",
           "Latitude", "Longitude", "Fonte")
VEICULOS = "query ($limite: Int, $pular: Int) { listVehicles(limit: $limite, offset: $pular) { id plate } }"
HISTORICO = """query ($id: ID!, $de: DateTime!, $ate: DateTime!) {
  listVehiclePositions(filter: {vehicleId: $id, fixTime: {startAt: $de, endAt: $ate}}) {
    latitude longitude fixTime speed valid address
  }
}"""


@dataclass
class Ponto:
    quando: datetime
    lat: float
    lon: float
    velocidade: float
    endereco: str = ""


@dataclass
class Parada:
    pontos: list[Ponto]
    antes: Ponto | None = None   # ultima leitura antes de parar
    depois: Ponto | None = None  # primeira leitura depois de sair
    lat: float = field(init=False)
    lon: float = field(init=False)

    def __post_init__(self) -> None:
        self.lat = median(p.lat for p in self.pontos)
        self.lon = median(p.lon for p in self.pontos)

    def _borda(self, a: datetime, b: datetime) -> tuple[float, float]:
        """Minutos somados a' parada e margem de erro, de um intervalo sem leitura."""
        metade = (b - a).total_seconds() / 120
        somado = min(metade, BORDA_MAX_MIN)
        return somado, metade * 2 - somado

    def tempos(self) -> tuple[datetime, datetime, float, float]:
        """Chegada, saida, minutos e margem. O caminhao chegou em algum momento
        entre duas leituras: vale o meio, e a margem diz quanto pode variar."""
        inicio, fim, margem = self.pontos[0].quando, self.pontos[-1].quando, 0.0
        if self.antes:
            somado, m = self._borda(self.antes.quando, inicio)
            inicio, margem = inicio - timedelta(minutes=somado), margem + m
        if self.depois:
            somado, m = self._borda(fim, self.depois.quando)
            fim, margem = fim + timedelta(minutes=somado), margem + m
        return inicio, fim, (fim - inicio).total_seconds() / 60, margem

    @property
    def medido(self) -> float:
        return (self.pontos[-1].quando - self.pontos[0].quando).total_seconds() / 60


def metros(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> float:
    x = radians(b_lon - a_lon) * cos(radians((a_lat + b_lat) / 2))
    return hypot(x, radians(b_lat - a_lat)) * 6371000


def achar_paradas(pontos: list[Ponto]) -> list[Parada]:
    """Trechos em que o caminhao ficou parado no mesmo lugar, em ordem."""
    pontos = sorted(pontos, key=lambda p: p.quando)
    grupos: list[list[int]] = []
    for i, p in enumerate(pontos):
        if p.velocidade > VELOCIDADE_PARADO:
            continue
        if grupos:
            ultimo = pontos[grupos[-1][-1]]
            primeiro = pontos[grupos[-1][0]]
            perto = metros(primeiro.lat, primeiro.lon, p.lat, p.lon) <= MESMO_LUGAR_M
            seguido = grupos[-1][-1] == i - 1 or p.quando - ultimo.quando <= timedelta(minutes=JUNTAR_MIN)
            if perto and seguido:
                grupos[-1].append(i)
                continue
        grupos.append([i])
    return [Parada([pontos[i] for i in g],
                   pontos[g[0] - 1] if g[0] else None,
                   pontos[g[-1] + 1] if g[-1] + 1 < len(pontos) else None) for g in grupos]


def separar_pontas(paradas: list[Parada], dia_fechado: bool) -> set[int]:
    """Posicao, na lista, das paradas da noite: a primeira e a ultima do dia e as
    coladas nelas no mesmo lugar. O rastreador as vezes acusa um movimento de
    madrugada, que corta a noite em duas."""
    pontas: set[int] = set()
    for ordem in (range(len(paradas)), range(len(paradas) - 1, -1, -1) if dia_fechado else ()):
        for i in ordem:
            ponta = paradas[ordem[0]]
            if (ponta.antes if ordem[0] == 0 else ponta.depois) is not None:
                break  # o dia comecou, ou acabou, com o caminhao andando
            if metros(ponta.lat, ponta.lon, paradas[i].lat, paradas[i].lon) > NO_CLIENTE_M:
                break
            pontas.add(i)
    return pontas


def _texto(valor: object) -> str:
    """Sem quebra de linha e sem comeco que a planilha leia como formula."""
    return " ".join(str(valor or "").split()).lstrip("=+-@")


def ler_csv(conteudo: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(conteudo.decode("utf-8-sig")), delimiter=";"))


def rotas_do_dia(posicoes: list[dict]) -> dict[str, list[str]]:
    """Placa -> romaneios que o caminhao levou no dia."""
    rotas: dict[str, list[str]] = {}
    for l in posicoes:
        for romaneio in filter(None, l["Romaneio"].split(" / ")):
            lista = rotas.setdefault(_placa(l["Placa"]), [])
            if romaneio not in lista:
                lista.append(romaneio)
    return rotas


def pontos_gravados(posicoes: list[dict]) -> dict[str, list[Ponto]]:
    pontos: dict[str, list[Ponto]] = {}
    for l in posicoes:
        pontos.setdefault(_placa(l["Placa"]), []).append(Ponto(
            datetime.fromisoformat(l["PosicaoEm"]).replace(tzinfo=BRASILIA), float(l["Latitude"]),
            float(l["Longitude"]), float(l["VelocidadeKmH"] or 0), l["Endereco"]))
    return pontos


def ler_veiculos(chave: str) -> dict[str, str]:
    """Placa -> identificador no rastreador."""
    veiculos, pular = {}, 0
    while True:
        pagina = consultar_infleet(chave, VEICULOS, {"limite": POR_PAGINA, "pular": pular})["listVehicles"]
        veiculos.update({_placa(v["plate"]): v["id"] for v in pagina if v.get("plate")})
        if len(pagina) < POR_PAGINA:
            return veiculos
        pular += POR_PAGINA


def ler_historico(chave: str, veiculo: str, dia: date, partes: int = 1) -> list[Ponto]:
    """O dia inteiro, em uma consulta ou dividido em `partes`."""
    inicio, passo = datetime.combine(dia, time(), BRASILIA), timedelta(days=1) / partes
    utc = lambda t: f"{t.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}"
    posicoes = []
    for n in range(partes):
        posicoes += consultar_infleet(chave, HISTORICO, {
            "id": veiculo, "de": utc(inicio + n * passo), "ate": utc(inicio + (n + 1) * passo)})["listVehiclePositions"]
    pontos = []
    for p in posicoes:
        quando = datetime.fromisoformat(p["fixTime"].replace("Z", "+00:00"))
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=timezone.utc)
        quando = quando.astimezone(BRASILIA)
        if p.get("valid") and quando.date() == dia:
            pontos.append(Ponto(quando, float(p["latitude"]), float(p["longitude"]),
                                float(p.get("speed") or 0), p.get("address") or ""))
    return sorted(pontos, key=lambda p: p.quando)


def esta_completo(historico: list[Ponto], gravados: list[Ponto]) -> bool:
    """O historico tem de cobrir o que ja' foi gravado. Pode ter algumas
    leituras a menos: o rastreador descarta umas depois."""
    folga = timedelta(minutes=30)
    return (len(historico) >= 0.8 * len(gravados)
            and historico[0].quando <= min(p.quando for p in gravados) + folga
            and historico[-1].quando >= max(p.quando for p in gravados) - folga)


def montar_linhas(dia: date, placa: str, pontos: list[Ponto], entregas: list[dict], enderecos: dict[str, str],
                  base: tuple[float, float], fonte: str, hoje: date) -> list[dict]:
    """Paradas de um caminhao em um dia. `entregas` = linhas do ENTREGAS das
    rotas que ele levava."""
    clientes: dict[str, dict] = {}
    for l in sorted(entregas, key=lambda l: l["DataRota"]):
        if l.get("Latitude") and l.get("Longitude"):
            clientes[l["CodigoCliente"]] = l  # o mesmo cliente em duas rotas: vale a mais nova
    sem_rota = {"DataRota": "", "Romaneio": "", "Motorista": ""}
    # Com duas cargas no caminhao, a parada fora dos clientes fica com a carga que
    # ele estava entregando (ver o fim da funcao); esta so' vale se nao houver nenhuma.
    rota = max(entregas, key=lambda l: (l["DataRota"], l["Romaneio"]), default=sem_rota)
    paradas = achar_paradas(pontos)
    pontas = separar_pontas(paradas, dia < hoje)
    linhas = []
    for i, parada in enumerate(paradas):
        chegada, saida, minutos, margem = parada.tempos()
        perto = sorted(((metros(parada.lat, parada.lon, float(c["Latitude"]), float(c["Longitude"])), codigo)
                        for codigo, c in clientes.items()))
        no_local = [codigo for m, codigo in perto if m <= NO_CLIENTE_M]
        aberta = parada.depois is None and dia == hoje
        # Onde o caminhao dormiu ou foi guardado nao e' tempo de entrega.
        if i in pontas or not HORA_INICIO <= chegada.hour < HORA_FIM:  # de madrugada ninguem entrega
            tipo = PONTA
        elif no_local:
            tipo = CLIENTE
        elif metros(parada.lat, parada.lon, *base) <= NA_BASE_M:
            tipo = NA_BASE
        else:
            tipo = FORA
        if aberta and tipo != CLIENTE:
            continue  # pode ser o fim do dia dele; entra quando o caminhao sair ou o dia fechar
        if (tipo == CLIENTE and minutos < MINIMO_CLIENTE_MIN) or (tipo in (FORA, NA_BASE) and parada.medido < MINIMO_FORA_MIN):
            continue
        cliente = clientes[no_local[0]] if tipo == CLIENTE else None
        observacao = []
        if aberta:
            observacao.append("Ainda parado na última leitura")
        if tipo != CLIENTE and perto and perto[0][0] <= 1000:
            m, codigo = perto[0]
            observacao.append(f"Cliente mais perto: {codigo} {clientes[codigo]['Cliente']}, a {round(m, -1):.0f} m")
        endereco = enderecos.get(no_local[0], "") if cliente else ""
        linhas.append(dict(zip(COLUNAS, (
            dia.isoformat(), (cliente or rota)["DataRota"], REVENDA, (cliente or rota)["Romaneio"],
            placa, (cliente or rota)["Motorista"], tipo, no_local[0] if cliente else "",
            _texto(cliente["Cliente"]) if cliente else "",
            _texto(endereco or next((p.endereco for p in parada.pontos if p.endereco), "")),
            f"{chegada:%H:%M}", f"{saida:%H:%M}", str(round(minutos)), str(round(margem)),
            " / ".join(no_local[1:]) if cliente else "", _texto(". ".join(observacao)),
            f"{parada.lat:.6f}", f"{parada.lon:.6f}", fonte))))
    atual = next((l for l in linhas if l["Tipo"] == CLIENTE), None)
    for l in linhas:
        if l["Tipo"] == CLIENTE:
            atual = l
        elif atual:
            l.update({c: atual[c] for c in ("DataRota", "Romaneio", "Motorista")})
    return linhas


def montar_csv(linhas: list[dict]) -> bytes:
    saida = io.StringIO()
    tabela = csv.DictWriter(saida, COLUNAS, delimiter=";", lineterminator="\r\n")
    tabela.writeheader()
    tabela.writerows(sorted(linhas, key=lambda l: (l["Data"], l["Placa"], l["Chegada"])))
    return saida.getvalue().encode("utf-8-sig")


def _ler(token: str, biblioteca: str, caminho: str) -> list[dict]:
    try:
        return ler_csv(ler_da_biblioteca(token, biblioteca, caminho))
    except ArquivoNaoEncontrado:
        return []


def enviar_ao_painel(mes: date, conteudo: bytes) -> None:
    """Para o botao Relatorio dos paineis: a gestao baixa com a entrada dela (supabase/relatorio)."""
    corpo = json.dumps({"github": identidade_do_github(PUBLICO), "mes": f"{mes:%m%Y}",
                        "arquivo": base64.b64encode(conteudo).decode()}).encode()
    _abrir(urllib.request.Request(SERVICO, corpo, {"Content-Type": "application/json"}), "Enviar o relatorio ao painel")


def _mes_anterior(dia: date) -> date:
    return dia.replace(day=1) - timedelta(days=1)


def main() -> None:
    chave = os.environ.get("INFLEET_TOKEN", "").strip()
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not chave or not biblioteca:
        print("Tempo de parada desligado (falta INFLEET_TOKEN ou SP_LISTA_CONFIRMACOES).")
        return
    agora = datetime.now(BRASILIA)
    hoje = agora.date()
    try:
        token = obter_token()
        try:
            controle = json.loads(ler_da_biblioteca(token, biblioteca, CONTROLE))
        except ArquivoNaoEncontrado:
            controle = {}
        if controle.get("versao") != VERSAO:
            controle = {"versao": VERSAO, "fechados": [], "feito": ""}
        if controle["feito"] and agora - datetime.fromisoformat(controle["feito"]) < timedelta(minutes=INTERVALO_MIN):
            print("Tempo de parada: ja' atualizado nesta hora.")
            return
        primeiro = max(INICIO, hoje - timedelta(days=DIAS_ATRAS))
        dias = [primeiro + timedelta(days=n) for n in range((hoje - primeiro).days + 1)]
        dias = [d for d in dias if d.isoformat() not in controle["fechados"]]

        # O acerto do mes anterior ainda muda no comeco do mes.
        meses = [hoje.replace(day=1)]
        if hoje.day <= DIAS_ACERTO:
            meses.insert(0, _mes_anterior(hoje).replace(day=1))
        lidos = {m.replace(day=1) for m in meses} | {(d - timedelta(days=DIAS_ROTA_ABERTA)).replace(day=1) for d in dias}
        entregas = {m: _ler(token, biblioteca, f"{REVENDA}/GERAL/ENTREGAS {m:%m%Y}.csv") for m in sorted(lidos)}
        por_romaneio: dict[str, list[dict]] = {}
        for l in (l for linhas in entregas.values() for l in linhas):
            if l["EmRota"] == "Sim":
                por_romaneio.setdefault(l["Romaneio"], []).append(l)
        base_clientes = baixar(token, f"{BASE}/Base Clientes/CLIENTES {REVENDA}.CSV")[0].decode("latin-1")
        enderecos = {c.codigo: c.endereco for c in ler_clientes(base_clientes).values()}
        base = float(os.environ["ORIGEM_LAT"]), float(os.environ["ORIGEM_LON"])

        try:
            veiculos = ler_veiculos(chave)
        except InfleetError as exc:
            print(f"::warning::Historico do rastreador nao respondeu; valem as posicoes gravadas ({exc})")
            veiculos = {}
        paradas = {m: _ler(token, biblioteca, f"{PASTA}/PARADAS/PARADAS {m:%m%Y}.csv")
                   for m in sorted({d.replace(day=1) for d in dias} | set(meses))}
        caminhoes = reserva = falhas = 0
        cortados: list[str] = []  # so' quantidades de leituras: o log e' publico
        for dia in dias:
            posicoes = _ler(token, biblioteca, f"{PASTA}/{dia:%m%Y}/POSICOES {dia.isoformat()}.csv")
            gravados = pontos_gravados(posicoes)
            linhas, completo = [], True
            for placa, romaneios in sorted(rotas_do_dia(posicoes).items()):
                fonte, pontos, tamanhos = "Histórico do rastreador", [], []
                # Dia com muitas leituras pode vir cortado: a segunda tentativa pede aos pedacos.
                for partes in (1, 8) if placa in veiculos else ():
                    try:
                        pontos = ler_historico(chave, veiculos[placa], dia, partes)
                    except InfleetError:
                        falhas += 1
                    tamanhos.append(f"{len(pontos)}/{len(gravados[placa])}")
                    if esta_completo(pontos, gravados[placa]):
                        break
                if not esta_completo(pontos, gravados[placa]):  # falhou ou veio cortado
                    # O que veio do historico se aproveita; as posicoes gravadas tapam o buraco.
                    fonte = "Histórico e posições de 10 em 10 min" if pontos else "Posições de 10 em 10 min"
                    pontos, completo = pontos + gravados[placa], False
                    reserva += 1
                    cortados.append(" e ".join(tamanhos))
                caminhoes += 1
                das_rotas = [l for r in romaneios for l in por_romaneio.get(r, [])]
                linhas += montar_linhas(dia, placa, pontos, das_rotas, enderecos, base, fonte, hoje)
            mes = dia.replace(day=1)
            paradas[mes] = [l for l in paradas[mes] if l["Data"] != dia.isoformat()] + linhas
            # O dia fecha depois que termina; se o historico falhou, tenta ate' o dia seguinte.
            if dia < hoje and (completo or dia < hoje - timedelta(days=1)):
                controle["fechados"].append(dia.isoformat())
        for mes, linhas in paradas.items():
            if linhas:
                gravar_na_biblioteca(token, biblioteca, f"{PASTA}/PARADAS/PARADAS {mes:%m%Y}.csv", montar_csv(linhas))
        controle["fechados"] = [d for d in controle["fechados"] if d >= primeiro.isoformat()]

        todas = [l for linhas in paradas.values() for l in linhas]
        pendente = False
        falha_no_painel = ""
        for mes in meses:
            conteudo = montar_relatorio(mes, todas, entregas.get(mes, []), enderecos, INICIO, ENTREGAS_DESDE, agora)
            try:
                gravar_na_biblioteca(token, biblioteca, f"{PASTA}/PARADAS/RELATORIO MOTORISTAS {mes:%m%Y}.xlsx", conteudo)
            except SharePointError as exc:
                if "HTTP 423" not in str(exc) and "HTTP 409" not in str(exc):
                    raise
                pendente = True
                print("::warning::O relatorio esta' aberto por alguem; a proxima execucao tenta de novo.")
            try:
                enviar_ao_painel(mes, conteudo)
            except SharePointError as exc:
                pendente, falha_no_painel = True, str(exc)
        if falha_no_painel:
            print(f"::warning::O relatorio do painel ficou para a proxima execucao ({falha_no_painel})")
        # Por ultimo: se algo falhar antes, a proxima execucao refaz.
        controle["feito"] = "" if pendente else agora.isoformat()
        gravar_na_biblioteca(token, biblioteca, CONTROLE, json.dumps(controle).encode())
    except (SharePointError, InfleetError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print(f"Tempo de parada: {len(dias)} dia(s), {caminhoes} caminhoes, {len(todas)} paradas no periodo, "
          f"{reserva} completados pelas posicoes de 10 em 10 min, {falhas} falha(s) do historico"
          + (f"; leituras do historico/gravadas: {', '.join(cortados)}" if cortados else ""))


if __name__ == "__main__":
    main()
