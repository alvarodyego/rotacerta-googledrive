"""
Os dois indices de devolucao de cada motorista no mes, para a tela inicial dele:

  faturamento: Vlr Retorno (coluna AP dos Pedidos) / Vlr Total (coluna AO)
  pedidos: pedidos com algum retorno / pedidos (coluna A, cada numero uma vez)

Pedido da empresa (01/01/2027). So' conta linha com codigo de motorista (coluna
W). Devolucao parcial conta como pedido devolvido. Os valores em reais nao saem
daqui: so' a porcentagem e a quantidade de pedidos vao para a funcao "indices" (supabase/indices/), que mostra a cada
motorista apenas a dele. O site e o repositorio sao publicos e nao recebem nada.

Conta as cargas que viram rota (mesmas placas de separar_ignoradas), com o
motorista da troca feita no painel, nas tres revendas. O pedido ainda sem acerto
entra no total com retorno zero: o indice sobe ate' o financeiro fechar.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from enviar_confirmacoes import DIAS_ACERTO
from pedidos_parser import (
    OCORRENCIA_VENDA, PLACAS_IGNORADAS, PLACAS_SO_VENDA, PedidosError, _codigo_cliente, _ler_csv, _placa, _quantidade,
)
from publicar_pedidos import BRASILIA, arquivos_de_pedidos
from revendas import ARAGUAINA, OUTRAS
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, _abrir, baixar, consultar, gravar_na_biblioteca, identidade_do_github,
    ler_da_biblioteca, obter_token,
)
from trocas_de_rota import ler_trocas, saiu_da_rota

COLUNAS = ("Pedido", "Romaneio", "Cliente", "Placa", "Mot", "Dt.Pedido", "Ocorr", "Vlr Total", "Vlr Retorno")
SERVICO = "https://nehrokxgytzigccwmtru.supabase.co/functions/v1/indices"
PUBLICO = "rota-certa-banco"
ESTADO = "indice-devolucao.json"  # na biblioteca: o que ja' foi enviado
FORMATO = 2  # mudar quando mudar a conta, para enviar tudo de novo

# mes (aaaa-mm) -> codigo do motorista -> a soma dele
Somas = dict[str, dict[str, "Soma"]]


@dataclass
class Soma:
    total: float = 0.0
    retorno: float = 0.0
    # Com a revenda junto: o numero do pedido se repete entre elas.
    pedidos: set[tuple[str, str]] = field(default_factory=set)
    devolvidos: set[tuple[str, str]] = field(default_factory=set)


def somar(texto: str, revenda: str, trocas: dict[str, dict[str, list[str]]], somas: Somas) -> None:
    cab, linhas = _ler_csv(texto, COLUNAS, "Arquivo de pedidos (indice)")
    ix = [cab.index(nome) for nome in COLUNAS]
    itens = []
    com_venda = set()
    for linha in linhas:
        pedido, romaneio, cliente, placa, motorista, data, ocorrencia, total, retorno = (linha[i].strip() for i in ix)
        placa, cliente = _placa(placa), _codigo_cliente(cliente)
        motorista = motorista.lstrip("0")
        # Sem carga montada, e cancelado, nao tem romaneio ou placa.
        if not motorista or not romaneio.strip("0") or not placa or placa in PLACAS_IGNORADAS or not re.fullmatch(r"\d\d/\d\d/\d{4}", data):
            continue
        iso = f"{data[6:]}-{data[3:5]}-{data[:2]}"
        if ocorrencia == OCORRENCIA_VENDA:
            com_venda.add((iso, romaneio, cliente))
        itens.append((iso, pedido, romaneio, cliente, placa, motorista, _quantidade(total), _quantidade(retorno)))
    for iso, pedido, romaneio, cliente, placa, motorista, total, retorno in itens:
        do_dia = trocas.get(iso, {})
        if placa in PLACAS_SO_VENDA and (iso, romaneio, cliente) not in com_venda or saiu_da_rota(do_dia, romaneio, cliente):
            continue
        codigo = do_dia.get(romaneio, [""])[0] or motorista
        soma = somas.setdefault(iso[:7], {}).setdefault(codigo, Soma())
        soma.total += total
        soma.retorno += retorno
        soma.pedidos.add((revenda, pedido))
        if retorno > 0:
            soma.devolvidos.add((revenda, pedido))


def resultados(somas: Somas) -> dict[str, dict[str, dict[str, float]]]:
    return {mes: {codigo: {"devolucao": round(100 * s.retorno / s.total, 2), "pedidos": len(s.pedidos), "devolvidos": len(s.devolvidos)}
                  for codigo, s in sorted(do_mes.items()) if s.total > 0 and re.fullmatch(r"[A-Z0-9]{1,20}", codigo)}
            for mes, do_mes in sorted(somas.items())}


def enviar(indices: dict[str, dict[str, dict[str, float]]]) -> None:
    corpo = json.dumps({"github": identidade_do_github(PUBLICO), "indices": indices}).encode()
    _abrir(urllib.request.Request(SERVICO, corpo, {"Content-Type": "application/json"}), "Enviar os indices")


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("Indice de devolucao: falta SP_LISTA_CONFIRMACOES.")
        return
    hoje = datetime.now(BRASILIA).date()

    def ler(caminho: str) -> dict:
        try:
            return json.loads(ler_da_biblioteca(token, biblioteca, caminho))
        except ArquivoNaoEncontrado:
            return {}

    try:
        token = obter_token()
        desde = (hoje - timedelta(days=DIAS_ACERTO)).replace(day=1)
        trocas = {r.codigo: ler_trocas(desde, r) for r in (ARAGUAINA, *OUTRAS)}
        versoes, da_revenda = {}, {}
        for revenda in (ARAGUAINA, *OUTRAS):
            for caminho in arquivos_de_pedidos(hoje, DIAS_ACERTO, revenda.codigo):
                try:
                    versoes[caminho] = consultar(token, caminho)
                    da_revenda[caminho] = revenda.codigo
                except ArquivoNaoEncontrado:
                    continue  # mes ainda sem arquivo
        resumo = hashlib.sha256(json.dumps([FORMATO, versoes, trocas], sort_keys=True).encode()).hexdigest()
        if ler(ESTADO).get("resumo") == resumo:
            print("Indice de devolucao: nada novo.")
            return
        somas: Somas = {}
        for caminho in versoes:
            revenda = da_revenda[caminho]
            somar(baixar(token, caminho)[0].decode("latin-1"), revenda, trocas[revenda], somas)
        indices = resultados(somas)
        enviar(indices)
        # Por ultimo: se o envio falhar, a proxima execucao tenta de novo.
        gravar_na_biblioteca(token, biblioteca, ESTADO, json.dumps({"resumo": resumo}).encode())
    except (SharePointError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print("Indice de devolucao: " + ", ".join(f"{mes} com {len(i)} motoristas" for mes, i in indices.items()))


if __name__ == "__main__":
    main()
