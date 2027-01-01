"""
Robo do Rota Certa: le os PEDIDOS e os CLIENTES no SharePoint, monta as rotas
de cada dia e as entrega ao servico que so' as abre depois do login
(enviar_rotas.py). As paginas sao montadas em PASTA, que o git ignora: nada com
dado de cliente entra no repositorio nem no site, que sao publicos. Em docs/ so'
muda a lista dos dias (manifest.json); quem faz o commit e' o publicar.yml.

- So' refaz um dia quando algo daquele dia mudou (carga, cliente, coordenada).
- Dias anteriores a INICIO, publicados pelo Google Drive, ficam como estao.
- As cargas de um dia sao entregues no dia seguinte. Por isso o dia corrente
  entra logo no filtro de data, mas so' vira a tela inicial depois das
  HORA_VIRADA: antes disso os motoristas ainda estao na rua com a rota
  anterior, e as cargas do dia ainda estao sendo fechadas.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import shutil
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone

from enviar_rotas import PaginaInesperada, enviar
from pedidos_parser import (
    Carga, PedidosError, dias_com_pedido, ler_clientes, montar_cargas, rotas_das_cargas,
    separar_ignoradas,
)
from revendas import ARAGUAINA, OUTRAS, Revenda
from route_optimizer import ParadaOtimizada, ResultadoRota, otimizar_todas
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, baixar, consultar, ler_lista, obter_token,
)
from site_generator import _ler_manifest, gerar_site

BASE = "00 - Base de Dados - OG"
REVENDA = ARAGUAINA.codigo  # a das etapas que so' tratam dela (confirmacoes, avisos, caminhoes)
LISTA_CONTATOS = "Contatos WhatsApp"
BRASILIA = timezone(timedelta(hours=-3))
INICIO = date(2026, 12, 27)  # primeiro dia montado pelos Pedidos
HORA_VIRADA = 17
# Aumente ao mudar o visual ou os botoes da rota, para o robo refazer as
# paginas ja' publicadas mesmo sem arquivo novo.
VERSAO_PAGINAS = 31
# Na virada do mes o ultimo dia do mes anterior ainda pode mudar.
DIAS_MES_ANTERIOR = 5
ARQUIVO_ESTADO = ".pedidos_state.json"
SEM_CONTATOS = "?"  # fim da marca do dia montado sem a lista de telefones
PASTA = "paginas"  # onde o robo monta as paginas; fora do git
SO_AS_OUTRAS = 3  # o workflow publica o que as outras revendas atualizaram e termina em erro


def _aviso(texto: str) -> str:
    return f'<div class="aviso-linha-reta">{texto}</div>\n'


def _clientes_fora(carga: Carga) -> str:
    return "; ".join(html.escape(f"{e.cliente} ({e.codigo_cliente}, pedido {e.pedido_num})")
                     for e in carga.sem_coordenada)


def montar_avisos(validas: dict[str, Carga], suspeitas: list[Carga]) -> tuple[dict[str, str], str]:
    """Avisos de cada rota (por romaneio) e da lista de rotas do dia."""
    por_rota = {
        r: _aviso("<b>Sem localização no mapa (ficam no fim da lista):</b> " + _clientes_fora(c))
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


def montar_resultados(validas: dict[str, Carga], origem_lat: float, origem_lon: float) -> dict[str, ResultadoRota]:
    """Rotas na melhor ordem. Cliente sem localizacao no cadastro vai para o fim
    da lista, com os mesmos botoes, mas fora do mapa: antes so' aparecia num
    aviso, e o motorista nao tinha como marcar a entrega. Carga em que ninguem
    tem localizacao (funcionario, fabrica, outra filial) segue fora das rotas."""
    resultados = otimizar_todas(rotas_das_cargas(validas), origem_lat, origem_lon)
    for r, resultado in resultados.items():
        inicio = len(resultado.ordem_otimizada) + 1
        resultado.ordem_otimizada += [
            ParadaOtimizada(n, e, 0.0, None) for n, e in enumerate(validas[r].sem_coordenada, inicio)]
    return resultados


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFD", texto).encode("ascii", "ignore").decode().strip().casefold()


def montar_contatos(itens: list[dict], revenda: Revenda = ARAGUAINA) -> dict[str, str]:
    """Codigo -> telefone, so' dos vendedores da revenda e do supervisor que
    recebe os avisos dela. O resto da lista (diretoria, credito...) nao sai daqui."""
    contatos = {}
    for item in itens:
        m = re.fullmatch(r"(Vendedor|Supervisor)\s+0*(\d+)", str(item.get("Title") or "").strip(), re.I)
        if not m or _sem_acento(str(item.get("Revenda") or "")) not in (_sem_acento(revenda.nome), "todas"):
            continue
        cargo, codigo = m[1].lower(), m[2]
        telefone = re.sub(r"\D", "", str(item.get("Telefone") or "")).lstrip("0")
        if len(telefone) in (10, 11):
            telefone = "55" + telefone
        if (cargo == "supervisor") == (codigo == revenda.supervisor) and re.fullmatch(r"55[1-9]{2}\d{8,9}", telefone):
            contatos[codigo] = telefone
    return contatos


def _assinar(contatos: dict[str, str]) -> str:
    """O estado e' publico: guarda so' a marca dos telefones, para saber se mudaram."""
    chave = os.environ.get("MS_CLIENT_ID", "").encode()
    return hmac.new(chave, json.dumps(sorted(contatos.items())).encode(), hashlib.sha256).hexdigest()[:16]


def _marca(validas: dict[str, Carga], suspeitas: list[Carga], contatos: str) -> str:
    """Muda quando muda algo que aparece na tela."""
    dados = [
        [c.romaneio, c.placa, c.motorista]
        + [[e.codigo_cliente, e.pedido_num, e.cliente, e.endereco, e.latitude, e.longitude,
            e.vendedores, e.telefones, e.notas]
           for e in c.entregas + c.sem_coordenada]
        for c in list(validas.values()) + suspeitas
    ]
    return hashlib.sha256(json.dumps([VERSAO_PAGINAS, contatos, sorted(dados, key=lambda d: d[0])]).encode()).hexdigest()[:16]


def _assinatura(estado: dict, contatos: dict[str, str] | None) -> str:
    """Marca dos telefones de agora ou, se a lista nao foi lida, a da ultima vez."""
    if contatos is None:
        contatos = estado.get("contatos", "")
    return contatos if isinstance(contatos, str) else _assinar(contatos)


def liberado(dia: date, agora: datetime) -> bool:
    """Se o dia ja' pode ser a tela inicial dos motoristas."""
    return dia < agora.date() or (dia == agora.date() and agora.hour >= HORA_VIRADA)


def atualizar(textos: list[str], texto_clientes: str, docs_dir: str, estado: dict,
              agora: datetime, origem_lat: float, origem_lon: float,
              revenda: Revenda = ARAGUAINA, contatos: dict[str, str] | None = None) -> list[str]:
    """Refaz em docs_dir os dias que mudaram e devolve o resumo de cada um.
    Sem `contatos` (lista nao lida), o dia que mudou sai sem os telefones dos
    vendedores e fica marcado com SEM_CONTATOS, para ser refeito depois."""
    clientes = ler_clientes(texto_clientes)
    marcas = estado.setdefault("dias", {})
    estado["contatos"] = assinatura = _assinatura(estado, contatos)
    publicados = {d["data"] for d in _ler_manifest(os.path.join(docs_dir, "historico"))}

    dias = {}
    for texto in textos:
        for dia in dias_com_pedido(texto):
            if dia < INICIO or dia > agora.date():
                continue
            validas, suspeitas = separar_ignoradas(montar_cargas(texto, clientes, dia))
            if rotas_das_cargas(validas):
                dias[dia] = (validas, suspeitas)

    candidatos = {date.fromisoformat(d) for d in publicados} | set(dias)
    inicial = max((d for d in candidatos if liberado(d, agora)), default=None)

    resumo = []
    for dia, (validas, suspeitas) in sorted(dias.items()):
        iso, marca = dia.isoformat(), _marca(validas, suspeitas, assinatura)
        vira_inicial = dia == inicial and estado.get("inicial") != iso
        if contatos is None:
            marca += SEM_CONTATOS
        if marcas.get(iso) in (marca, marca.removesuffix(SEM_CONTATOS)) and not vira_inicial:
            continue
        resultados = montar_resultados(validas, origem_lat, origem_lon)
        por_rota, lista = montar_avisos(validas, suspeitas)
        gerar_site(resultados, docs_dir, origem_lat, origem_lon, data_referencia=dia,
                   tela_inicial=dia == inicial, avisos_rotas=por_rota, aviso_lista=lista, contatos=contatos, revenda=revenda)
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


def arquivos_de_pedidos(hoje: date, dias_mes_anterior: int = DIAS_MES_ANTERIOR, revenda: str = REVENDA) -> list[str]:
    meses = [hoje]
    if hoje.day <= dias_mes_anterior:
        meses.append(hoje.replace(day=1) - timedelta(days=1))
    return [f"{BASE}/Pedidos/PEDIDOS {revenda} {m:%m%Y}.CSV" for m in meses]


def levar_dias(de: str, para: str, revenda: Revenda) -> None:
    """Copia a lista dos dias publicados entre docs/ e a pasta das paginas."""
    origem = os.path.join(de, revenda.pasta, "historico", "manifest.json")
    if os.path.isfile(origem):
        destino = os.path.join(para, revenda.pasta, "historico", "manifest.json")
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        shutil.copyfile(origem, destino)


def atualizar_revenda(token: str, revenda: Revenda, docs: str, paginas: str, estado: dict, agora: datetime,
                      origem: tuple[float, float], contatos: dict[str, str] | None) -> None:
    """Le os arquivos da revenda, refaz as paginas que mudaram e as entrega ao
    servico. So' mexe em `estado` e em docs/ no fim: se falhar no meio, a
    proxima execucao tenta de novo."""
    versoes = {}
    for caminho in arquivos_de_pedidos(agora.date(), revenda=revenda.codigo):
        try:
            versoes[caminho] = consultar(token, caminho)
        except ArquivoNaoEncontrado:
            continue  # arquivo do mes ainda nao criado, ou ja' arquivado
    if not versoes:
        raise SharePointError("Nenhum arquivo de Pedidos encontrado na pasta.")
    caminhos = list(versoes)
    base = f"{BASE}/Base Clientes/CLIENTES {revenda.codigo}.CSV"
    versoes[base] = consultar(token, base)
    # Sem arquivo novo, so' ha' o que fazer quando passa a hora da virada.
    momento = f"{agora:%Y-%m-%d} {agora.hour >= HORA_VIRADA} v{VERSAO_PAGINAS}"
    if (estado.get("versoes") == versoes and estado.get("momento") == momento
            and estado.get("contatos") == _assinatura(estado, contatos)
            and (contatos is None or not any(m.endswith(SEM_CONTATOS) for m in estado.get("dias", {}).values()))):
        print(f"{revenda.nome}: nenhum arquivo novo no SharePoint.")
        return
    novo = {**estado, "dias": dict(estado.get("dias", {}))}
    textos = [baixar(token, c)[0].decode("latin-1") for c in caminhos]
    levar_dias(docs, paginas, revenda)
    resumo = atualizar(textos, baixar(token, base)[0].decode("latin-1"), os.path.join(paginas, revenda.pasta), novo, agora, *origem, revenda=revenda, contatos=contatos)
    if resumo:
        enviar(paginas, revenda)
        levar_dias(paginas, docs, revenda)
    print("\n".join(f"{revenda.nome}, {r}" for r in resumo) or f"{revenda.nome}: arquivo novo, mas nenhuma rota mudou.")
    estado.update(novo, versoes=versoes, momento=momento)


def main() -> None:
    repo = os.path.dirname(os.path.abspath(__file__))
    docs, paginas = os.path.join(repo, "docs"), os.path.join(repo, PASTA)
    caminho_estado = os.path.join(repo, ARQUIVO_ESTADO)
    estado: dict = {}
    if os.path.isfile(caminho_estado):
        with open(caminho_estado, encoding="utf-8") as f:
            estado = json.load(f)
    agora = datetime.now(BRASILIA)
    falha = ""
    try:
        token = obter_token()
    except SharePointError as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    try:
        lista = ler_lista(token, LISTA_CONTATOS, ("Title", "Telefone", "Revenda"))
    except SharePointError as exc:
        lista = None
        print(f"::warning::Contatos do WhatsApp nao lidos; so' sai sem eles o dia que mudar agora ({exc}).")
    contatos = {r.codigo: montar_contatos(lista, r) if lista else None for r in (ARAGUAINA, *OUTRAS)}
    if lista:
        print("Telefones de vendedor e supervisor: " + ", ".join(
            f"{r.nome} {len(contatos[r.codigo])}" for r in (ARAGUAINA, *OUTRAS)) + ".")
    try:
        atualizar_revenda(token, ARAGUAINA, docs, paginas, estado, agora,
                          (float(os.environ["ORIGEM_LAT"]), float(os.environ["ORIGEM_LON"])), contatos[ARAGUAINA.codigo])
    except (SharePointError, PedidosError, PaginaInesperada) as exc:
        falha = str(exc)
    # O estado das outras fica separado. Problema em uma revenda nao
    # segura as rotas das outras; nestas duas so' avisa.
    for revenda in OUTRAS:
        dela = estado.setdefault("revendas", {}).setdefault(revenda.codigo, {})
        try:
            atualizar_revenda(token, revenda, docs, paginas, dela, agora, revenda.origem, contatos[revenda.codigo])
        except Exception as exc:  # noqa: BLE001
            # So' o tipo dos erros inesperados: o log e' publico.
            texto = exc if isinstance(exc, (SharePointError, PedidosError, PaginaInesperada)) else type(exc).__name__
            print(f"::warning::{revenda.nome} nao foi atualizada: {texto}")
    with open(caminho_estado, "w", encoding="utf-8") as f:
        json.dump(estado, f, indent=2)
    if falha:
        print(f"NAO DEU CERTO: {ARAGUAINA.nome}: {falha}", file=sys.stderr)
        sys.exit(SO_AS_OUTRAS)


if __name__ == "__main__":
    main()
