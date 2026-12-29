"""
Robo do Rota Certa: le os PEDIDOS e os CLIENTES no SharePoint, monta as rotas
de cada dia e atualiza docs/ (quem faz o commit e' o workflow publicar.yml).

- So' refaz um dia quando algo daquele dia mudou (carga, cliente, coordenada).
- Dias publicados antes pelo Google Drive ficam como estao.
- As cargas de um dia sao entregues no dia seguinte. Por isso o dia corrente
  entra logo no filtro de data, mas so' vira a tela inicial depois das
  HORA_VIRADA: antes disso os motoristas ainda estao na rua com a rota
  anterior, e as cargas do dia ainda estao sendo fechadas.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

from pedidos_parser import (
    Carga, PedidosError, dias_com_pedido, ler_clientes, montar_cargas, rotas_das_cargas,
    separar_ignoradas,
)
from route_optimizer import otimizar_todas
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, baixar, consultar, ler_lista, obter_token,
)
from site_generator import SUPERVISOR, _ler_manifest, gerar_site

BASE = "00 - Base de Dados - OG"
REVENDA = "3674"  # Araguaina
LISTA_CONTATOS = "Contatos WhatsApp"
REVENDA_CONTATOS = ("Araguaína", "Todas")  # coluna Revenda dessa lista
BRASILIA = timezone(timedelta(hours=-3))
INICIO = date(2026, 12, 27)  # primeiro dia montado pelos Pedidos
HORA_VIRADA = 17
# Aumente ao mudar o visual ou os botoes da rota, para o robo refazer as
# paginas ja' publicadas mesmo sem arquivo novo.
VERSAO_PAGINAS = 18
# Na virada do mes o ultimo dia do mes anterior ainda pode mudar.
DIAS_MES_ANTERIOR = 5
ARQUIVO_ESTADO = ".pedidos_state.json"


def _aviso(texto: str) -> str:
    return f'<div class="aviso-linha-reta">{texto}</div>\n'


def _clientes_fora(carga: Carga) -> str:
    return "; ".join(html.escape(f"{e.cliente} ({e.codigo_cliente}, pedido {e.pedido_num})")
                     for e in carga.sem_coordenada)


def montar_avisos(validas: dict[str, Carga], suspeitas: list[Carga]) -> tuple[dict[str, str], str]:
    """Avisos de cada rota (por romaneio) e da lista de rotas do dia."""
    por_rota = {
        r: _aviso("<b>Também estão nesta carga, sem localização no mapa:</b> " + _clientes_fora(c))
        for r, c in validas.items() if c.entregas and c.sem_coordenada
    }
    lista = ""
    for c in validas.values():
        if c.sem_coordenada:
            lista += _aviso(f"<b>{html.escape(c.placa)}, sem localização no mapa:</b> {_clientes_fora(c)}")
    for c in suspeitas:
        n = len(c.entregas) + len(c.sem_coordenada)
        lista += _aviso(f"<b>Conferir a placa:</b> a carga {html.escape(c.romaneio)} tem {n} paradas, mas está "
                        f"na placa {html.escape(c.placa)}, que não entra nas rotas.")
    return por_rota, lista


def montar_contatos(itens: list[dict]) -> dict[str, str]:
    """Codigo -> telefone, so' dos vendedores e do supervisor que recebe os
    avisos. O resto da lista (diretoria, credito...) nao pode ir para o site."""
    contatos = {}
    for item in itens:
        m = re.fullmatch(r"(Vendedor|Supervisor)\s+0*(\d+)", str(item.get("Title") or "").strip(), re.I)
        if not m or str(item.get("Revenda") or "").strip() not in REVENDA_CONTATOS:
            continue
        cargo, codigo = m[1].lower(), m[2]
        telefone = re.sub(r"\D", "", str(item.get("Telefone") or "")).lstrip("0")
        if len(telefone) in (10, 11):
            telefone = "55" + telefone
        if (cargo == "supervisor") == (codigo == SUPERVISOR) and re.fullmatch(r"55[1-9]{2}\d{8,9}", telefone):
            contatos[codigo] = telefone
    return contatos


def _marca(validas: dict[str, Carga], suspeitas: list[Carga], contatos: dict[str, str]) -> str:
    """Muda quando muda algo que aparece na tela."""
    dados = [
        [c.romaneio, c.placa, c.motorista]
        + [[e.codigo_cliente, e.pedido_num, e.cliente, e.endereco, e.latitude, e.longitude,
            e.vendedores, e.telefones]
           for e in c.entregas + c.sem_coordenada]
        for c in list(validas.values()) + suspeitas
    ]
    return hashlib.sha256(json.dumps([VERSAO_PAGINAS, sorted(contatos.items()), sorted(dados, key=lambda d: d[0])]).encode()).hexdigest()[:16]


def liberado(dia: date, agora: datetime) -> bool:
    """Se o dia ja' pode ser a tela inicial dos motoristas."""
    return dia < agora.date() or (dia == agora.date() and agora.hour >= HORA_VIRADA)


def atualizar(textos: list[str], texto_clientes: str, docs_dir: str, estado: dict,
              agora: datetime, origem_lat: float, origem_lon: float) -> list[str]:
    """Refaz em docs_dir os dias que mudaram e devolve o resumo de cada um."""
    clientes = ler_clientes(texto_clientes)
    marcas = estado.setdefault("dias", {})
    contatos = estado.get("contatos", {})
    publicados = {d["data"] for d in _ler_manifest(os.path.join(docs_dir, "historico"))}

    dias = {}
    for texto in textos:
        for dia in dias_com_pedido(texto):
            iso = dia.isoformat()
            do_drive = iso in publicados and iso not in marcas
            if dia < INICIO or dia > agora.date() or do_drive:
                continue
            validas, suspeitas = separar_ignoradas(montar_cargas(texto, clientes, dia))
            if rotas_das_cargas(validas):
                dias[dia] = (validas, suspeitas)

    candidatos = {date.fromisoformat(d) for d in publicados} | set(dias)
    inicial = max((d for d in candidatos if liberado(d, agora)), default=None)

    resumo = []
    for dia, (validas, suspeitas) in sorted(dias.items()):
        iso, marca = dia.isoformat(), _marca(validas, suspeitas, contatos)
        vira_inicial = dia == inicial and estado.get("inicial") != iso
        if marcas.get(iso) == marca and not vira_inicial:
            continue
        resultados = otimizar_todas(rotas_das_cargas(validas), origem_lat, origem_lon)
        por_rota, lista = montar_avisos(validas, suspeitas)
        gerar_site(resultados, docs_dir, origem_lat, origem_lon, data_referencia=dia,
                   tela_inicial=dia == inicial, avisos_rotas=por_rota, aviso_lista=lista, contatos=contatos)
        marcas[iso] = marca
        if dia == inicial:
            estado["inicial"] = iso
        resumo.append(
            f"{dia:%d/%m/%Y}: {len(resultados)} rotas, "
            f"{sum(len(r.ordem_otimizada) for r in resultados.values())} paradas, "
            f"{sum(len(c.sem_coordenada) for c in validas.values())} sem coordenada, "
            f"{len(suspeitas)} para conferir, "
            f"{sum(bool(e.telefones) for c in validas.values() for e in c.entregas)} com telefone, "
            f"{sum(not r.usou_distancia_real for r in resultados.values())} em linha reta"
            + (" (tela inicial)" if dia == inicial else ""))
    return resumo


def arquivos_de_pedidos(hoje: date, dias_mes_anterior: int = DIAS_MES_ANTERIOR) -> list[str]:
    meses = [hoje]
    if hoje.day <= dias_mes_anterior:
        meses.append(hoje.replace(day=1) - timedelta(days=1))
    return [f"{BASE}/Pedidos/PEDIDOS {REVENDA} {m:%m%Y}.CSV" for m in meses]


def main() -> None:
    repo = os.path.dirname(os.path.abspath(__file__))
    caminho_estado = os.path.join(repo, ARQUIVO_ESTADO)
    estado: dict = {}
    if os.path.isfile(caminho_estado):
        with open(caminho_estado, encoding="utf-8") as f:
            estado = json.load(f)
    agora = datetime.now(BRASILIA)
    try:
        token = obter_token()
        caminhos = []
        versoes = {}
        for caminho in arquivos_de_pedidos(agora.date()):
            try:
                versoes[caminho] = consultar(token, caminho)
                caminhos.append(caminho)
            except ArquivoNaoEncontrado:
                continue  # arquivo do mes ainda nao criado, ou ja' arquivado
        if not caminhos:
            raise SharePointError("Nenhum arquivo de Pedidos encontrado na pasta.")
        base = f"{BASE}/Base Clientes/CLIENTES {REVENDA}.CSV"
        versoes[base] = consultar(token, base)
        contatos = estado.get("contatos", {})
        try:
            contatos = montar_contatos(ler_lista(token, LISTA_CONTATOS, ("Title", "Telefone", "Revenda"))) or contatos
        except SharePointError as exc:
            print(f"Contatos do WhatsApp nao lidos; valem os ultimos ({exc}).")
        # Sem arquivo novo, so' ha' o que fazer quando passa a hora da virada.
        momento = f"{agora:%Y-%m-%d} {agora.hour >= HORA_VIRADA} v{VERSAO_PAGINAS}"
        if (estado.get("versoes") == versoes and estado.get("momento") == momento
                and estado.get("contatos", {}) == contatos):
            print("Nenhum arquivo novo no SharePoint.")
            return
        estado["contatos"] = contatos
        textos = [baixar(token, c)[0].decode("latin-1") for c in caminhos]
        resumo = atualizar(textos, baixar(token, base)[0].decode("latin-1"), os.path.join(repo, "docs"),
                           estado, agora, float(os.environ["ORIGEM_LAT"]), float(os.environ["ORIGEM_LON"]))
    except (SharePointError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print("\n".join(resumo) or "Arquivo novo, mas nenhuma rota mudou.")
    estado["versoes"], estado["momento"] = versoes, momento
    with open(caminho_estado, "w", encoding="utf-8") as f:
        json.dump(estado, f, indent=2)


if __name__ == "__main__":
    main()
