"""
Troca de motorista e de placa feita no painel do supervisor (ou na
administracao), guardada no Firestore. O app do motorista le de la' na hora;
aqui o robo leva a mesma troca para o que grava no SharePoint.

O arquivo de PEDIDOS nao muda: ele sai do ERP, que o substitui inteiro. Trocas
em dias montados pelo Google Drive nao entram, porque o codigo da rota nao e' o
romaneio.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import replace
from datetime import date

from pedidos_parser import Carga, _placa
from revendas import ARAGUAINA, Revenda
from sharepoint_client import _abrir
from site_generator import FIREBASE_CONFIG, FIRESTORE_COLECAO_AJUSTES

FIRESTORE = (f"https://firestore.googleapis.com/v1/projects/{FIREBASE_CONFIG['projectId']}"
             "/databases/(default)/documents:runQuery")

# dia -> romaneio -> [motorista, placa, *fora]; "" = nao mudou. "fora" sao os
# clientes retirados da rota no painel, ou TUDO quando a rota foi excluida.
TUDO = "*"
Trocas = dict[str, dict[str, list[str]]]


def consultar_ajustes(desde: date) -> list[dict]:
    consulta = {"from": [{"collectionId": FIRESTORE_COLECAO_AJUSTES}], "where": {"fieldFilter": {
        "field": {"fieldPath": "data"}, "op": "GREATER_THAN_OR_EQUAL", "value": {"stringValue": desde.isoformat()}}}}
    req = urllib.request.Request(FIRESTORE, data=json.dumps({"structuredQuery": consulta}).encode(),
                                 headers={"Content-Type": "application/json"})
    return [r["document"] for r in json.loads(_abrir(req, "Ler trocas do painel")) if "document" in r]


def ler_trocas(desde: date, revenda: Revenda = ARAGUAINA, docs: list[dict] | None = None) -> Trocas:
    """As trocas de uma revenda. "docs" aproveita uma consulta ja' feita, que
    vem com as tres revendas."""
    trocas: Trocas = {}
    excluidas = []
    for doc in consultar_ajustes(desde) if docs is None else docs:
        campos = doc.get("fields", {})
        dia, rota, motorista, placa = (str(campos.get(c, {}).get("stringValue", "")).strip()
                                       for c in ("data", "rota_id", "motorista_numero", "veiculo"))
        # O banco e' aberto: so' passa o que tem cara de motorista e de placa.
        motorista = motorista.lstrip("0") if re.fullmatch(r"[0-9]{1,4}", motorista) else ""
        placa = _placa(placa)
        placa = placa if re.fullmatch(r"[A-Z]{3}-[0-9][A-Z0-9][0-9]{2}", placa) else ""
        fora = sorted({c for v in campos.get("removidos", {}).get("arrayValue", {}).get("values", [])
                       if re.fullmatch(r"[0-9]{8}", c := str(v.get("stringValue", "")))})
        # O romaneio se repete entre as revendas: o dia diz de qual delas e'.
        do_banco, dia = dia, dia[:10]
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", dia) or do_banco != revenda.dia_banco(dia) or not rota:
            continue
        # A exclusao e' um registro separado do ajuste da mesma rota.
        if rota.startswith("excluida_"):
            excluidas.append((dia, rota.removeprefix("excluida_")))
        elif motorista or placa or fora:
            trocas.setdefault(dia, {})[rota] = [motorista, placa, *fora]
    for dia, rota in excluidas:
        trocas.setdefault(dia, {})[rota] = [*trocas.get(dia, {}).get(rota, ["", ""])[:2], TUDO]
    return trocas


def saiu_da_rota(do_dia: dict[str, list[str]], romaneio: str, codigo: str) -> bool:
    """O administrativo excluiu a rota ou tirou este cliente dela."""
    fora = do_dia.get(romaneio, [])[2:]
    return TUDO in fora or codigo in fora


def aplicar_trocas(cargas: dict[str, Carga], do_dia: dict[str, list[str]]) -> dict[str, Carga]:
    """Use depois de separar_ignoradas: a regra das placas vale pela original."""
    return {r: replace(c, motorista=do_dia[r][0] or c.motorista, placa=do_dia[r][1] or c.placa)
            if r in do_dia else c for r, c in cargas.items()}
