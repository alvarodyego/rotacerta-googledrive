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
from sharepoint_client import _abrir
from site_generator import FIREBASE_CONFIG, FIRESTORE_COLECAO_AJUSTES

FIRESTORE = (f"https://firestore.googleapis.com/v1/projects/{FIREBASE_CONFIG['projectId']}"
             "/databases/(default)/documents:runQuery")

# dia -> romaneio -> [motorista, placa]; "" = nao mudou
Trocas = dict[str, dict[str, list[str]]]


def _consultar(desde: date) -> list[dict]:
    consulta = {"from": [{"collectionId": FIRESTORE_COLECAO_AJUSTES}], "where": {"fieldFilter": {
        "field": {"fieldPath": "data"}, "op": "GREATER_THAN_OR_EQUAL", "value": {"stringValue": desde.isoformat()}}}}
    req = urllib.request.Request(FIRESTORE, data=json.dumps({"structuredQuery": consulta}).encode(),
                                 headers={"Content-Type": "application/json"})
    return [r["document"] for r in json.loads(_abrir(req, "Ler trocas do painel")) if "document" in r]


def ler_trocas(desde: date) -> Trocas:
    trocas: Trocas = {}
    for doc in _consultar(desde):
        campos = doc.get("fields", {})
        dia, rota, motorista, placa = (str(campos.get(c, {}).get("stringValue", "")).strip()
                                       for c in ("data", "rota_id", "motorista_numero", "veiculo"))
        # O banco e' aberto: so' passa o que tem cara de motorista e de placa.
        motorista = motorista.lstrip("0") if re.fullmatch(r"[0-9]{1,4}", motorista) else ""
        placa = _placa(placa)
        placa = placa if re.fullmatch(r"[A-Z]{3}-[0-9][A-Z0-9][0-9]{2}", placa) else ""
        if re.fullmatch(r"\d{4}-\d\d-\d\d", dia) and rota and (motorista or placa):
            trocas.setdefault(dia, {})[rota] = [motorista, placa]
    return trocas


def aplicar_trocas(cargas: dict[str, Carga], do_dia: dict[str, list[str]]) -> dict[str, Carga]:
    """Use depois de separar_ignoradas: a regra das placas vale pela original."""
    return {r: replace(c, motorista=do_dia[r][0] or c.motorista, placa=do_dia[r][1] or c.placa)
            if r in do_dia else c for r, c in cargas.items()}
