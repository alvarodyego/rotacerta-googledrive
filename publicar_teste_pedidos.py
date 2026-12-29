"""
Pagina de TESTE com as rotas montadas pelos PEDIDOS do SharePoint, em
docs/teste-pedidos/, para comparar com as rotas em uso (que continuam vindo do
Google Drive). Mostra so' o ultimo dia com carga fechada e nao mexe em nenhuma
outra pagina.

A pagina de teste nao conversa com o Firebase nem divide a memoria do aparelho
com o aplicativo em uso: marcar entrega aqui nao aparece no painel nem na rota
de verdade, e a localizacao de quem abre nao e' registrada.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sys
from datetime import date, datetime, timedelta, timezone

import site_generator as sg
from pedidos_parser import (
    Carga, Cliente, PedidosError, dias_com_pedido, ler_clientes, montar_cargas,
    rotas_das_cargas, separar_ignoradas,
)
from route_optimizer import otimizar_todas
from sharepoint_client import SharePointError, baixar, obter_token

BASE = "00 - Base de Dados - OG"
REVENDA = "3674"  # Araguaina
BRASILIA = timezone(timedelta(hours=-3))
FAIXA = ('<div class="aviso-linha-reta"><b>PÁGINA DE TESTE.</b> Rotas montadas pelos Pedidos, '
         'só para conferência. Motorista: use o aplicativo normal.</div>')


def _trocar(texto: str, antigo: str, novo: str) -> str:
    """Troca que falha alto: se o modelo da pagina mudar, e' melhor nao
    publicar do que publicar um teste ligado ao aplicativo em uso."""
    if antigo not in texto:
        raise RuntimeError(f"Modelo da pagina mudou, nao achei: {antigo[:50]!r}")
    return texto.replace(antigo, novo)


def _tirar(texto: str, padrao: str) -> str:
    novo, n = re.subn(padrao, "", texto, flags=re.S)
    if not n:
        raise RuntimeError(f"Modelo da pagina mudou, nao achei: {padrao[:50]!r}")
    return novo


def isolar(pagina: str) -> str:
    """Desliga a pagina do aplicativo em uso (Firebase, atalho do celular) e
    poe a faixa de teste."""
    pagina = _tirar(pagina, r'<script src="[^"]*firebasejs[^"]*"></script>\n?')
    pagina = _trocar(pagina, json.dumps(sg.FIREBASE_CONFIG), "null")
    pagina = _tirar(pagina, r'<link rel="manifest"[^>]*>\n?')
    pagina = _trocar(pagina, "<title>", '<meta name="robots" content="noindex">\n<title>TESTE - ')
    return _trocar(pagina, "</header>", "</header>\n" + FAIXA)


def _avisos(cargas: dict[str, Carga], suspeitas: list[Carga]) -> str:
    itens = [
        f"<li>{html.escape(c.placa)}: {html.escape(e.codigo_cliente)} - {html.escape(e.cliente)}</li>"
        for c in cargas.values() for e in c.sem_coordenada
    ]
    texto = ""
    if itens:
        texto += ('<div class="aviso-linha-reta"><b>Clientes sem coordenada, fora do mapa '
                  f'({len(itens)}):</b><ul>{"".join(itens)}</ul></div>')
    for c in suspeitas:
        n = len(c.entregas) + len(c.sem_coordenada)
        texto += (f'<div class="aviso-linha-reta">A carga {html.escape(c.romaneio)} está na placa '
                  f'{html.escape(c.placa)}, que é ignorada, mas tem {n} paradas. Confira a placa.</div>')
    return texto


def ultimo_dia_fechado(texto: str, base: dict[str, Cliente]) -> tuple[date, dict[str, Carga], list[Carga]]:
    """Dia mais recente que ja' tem carga com romaneio, placa e cliente no mapa."""
    for dia in sorted(dias_com_pedido(texto), reverse=True):
        validas, suspeitas = separar_ignoradas(montar_cargas(texto, base, dia))
        if rotas_das_cargas(validas):
            return dia, validas, suspeitas
    raise PedidosError("Nenhum dia com carga fechada no arquivo de pedidos.")


def gerar(texto_pedidos: str, texto_clientes: str, salvo_em: str, destino: str,
          origem_lat: float, origem_lon: float) -> str:
    """Escreve a pagina de teste em `destino` e devolve o resumo para o log."""
    base = ler_clientes(texto_clientes)
    dia, validas, suspeitas = ultimo_dia_fechado(texto_pedidos, base)
    resultados = otimizar_todas(rotas_das_cargas(validas), origem_lat, origem_lon)

    shutil.rmtree(destino, ignore_errors=True)
    dia_br = dia.strftime("%d/%m/%Y")
    salvo_br = datetime.fromisoformat(salvo_em.replace("Z", "+00:00")).astimezone(BRASILIA)
    arquivos = sg._gerar_paginas(
        resultados, destino, origem_lat, origem_lon,
        datetime.now(BRASILIA).strftime("%d/%m/%Y %H:%M"),
        titulo_pagina=f"Rotas de {dia_br} pelos Pedidos",
        manifest_rel="", historico_base_rel="", hoje_rel="../index.html",
        data_atual_iso=dia.isoformat(), data_atual_br=dia_br,
    )
    for nome in arquivos:
        caminho = os.path.join(destino, nome)
        with open(caminho, encoding="utf-8") as f:
            pagina = isolar(f.read())
        if nome == "index.html":
            # Sem filtro de data: ele levaria para as rotas em uso.
            pagina = _tirar(pagina, r'<div class="filtro-data">.*?</div>\n')
            pagina = _tirar(pagina, r"<script>.*?</script>\n?")
            pagina = _trocar(pagina, "<main>", (
                f"{_avisos(validas, suspeitas)}<main>\n  <p>Arquivo de Pedidos salvo em "
                f"{salvo_br:%d/%m/%Y às %H:%M}.</p>"))
        else:
            pagina = _trocar(pagina, "return 'status_'", "return 'teste_pedidos_status_'")
        # O logo leva para o inicio do teste, nao para o aplicativo em uso.
        pagina = _trocar(pagina, 'class="topo-logo" href="../', 'class="topo-logo" href="')
        with open(caminho, "w", encoding="utf-8") as f:
            f.write(pagina)

    paradas = sum(len(r.ordem_otimizada) for r in resultados.values())
    sem = sum(len(c.sem_coordenada) for c in validas.values())
    reta = sum(not r.usou_distancia_real for r in resultados.values())
    return (f"{dia_br}: {len(resultados)} rotas, {paradas} paradas, {sem} sem coordenada, "
            f"{len(suspeitas)} para conferir, {reta} em linha reta")


def baixar_pedidos(token: str, hoje: date) -> tuple[bytes, str]:
    """Pedidos do mes. Na virada, enquanto o arquivo novo nao existe, usa o do
    mes anterior."""
    anterior = hoje.replace(day=1) - timedelta(days=1)
    caminho = f"{BASE}/Pedidos/PEDIDOS {REVENDA} {{:%m%Y}}.CSV"
    try:
        return baixar(token, caminho.format(hoje))
    except SharePointError as exc:
        if "HTTP 404" not in str(exc):
            raise
    return baixar(token, caminho.format(anterior))


def main() -> None:
    destino = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "teste-pedidos")
    marca = os.path.join(destino, "estado.json")
    try:
        token = obter_token()
        pedidos, pedidos_em = baixar_pedidos(token, datetime.now(BRASILIA).date())
        clientes, clientes_em = baixar(token, f"{BASE}/Base Clientes/CLIENTES {REVENDA}.CSV")
        estado = {"pedidos": pedidos_em, "clientes": clientes_em}
        if os.path.isfile(marca) and os.environ.get("FORCAR") != "true":
            with open(marca, encoding="utf-8") as f:
                if json.load(f) == estado:
                    print("Nenhum arquivo novo no SharePoint.")
                    return
        print(gerar(pedidos.decode("latin-1"), clientes.decode("latin-1"), pedidos_em, destino,
                    float(os.environ["ORIGEM_LAT"]), float(os.environ["ORIGEM_LON"])))
        with open(marca, "w", encoding="utf-8") as f:
            json.dump(estado, f)
    except (SharePointError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")


if __name__ == "__main__":
    main()
