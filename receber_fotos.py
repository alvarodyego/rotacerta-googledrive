"""
Leva para a biblioteca "Confirmacoes de Entrega" as fotos que os motoristas
batem em Devolucao e em Voltar depois / Fechado (botao em docs/app.js):

  <revenda>/GERAL/FOTOS/<Mes aaaa>/<dd-mm-aaaa>/<codigo> <cliente> - Motorista <nº> - <hora> - <situacao>.jpg

O banco do aplicativo (Firestore) aceita leitura sem login, entao a foto chega
cifrada: o celular usa a chave publica (docs/foto-chave.json) e so' quem tem a
privada abre. A privada fica na propria biblioteca restrita e e' criada aqui na
primeira execucao. Depois de gravada, a foto e' apagada do Firestore.

Qualquer pessoa pode mandar foto para aquele banco: nada do que chega e' confiavel.
O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import urllib.request
from datetime import datetime

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from enviar_confirmacoes import _consultar_marcacoes
from publicar_pedidos import BRASILIA
from revendas import ARAGUAINA, OUTRAS
from site_generator import FIREBASE_CONFIG
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, _abrir, gravar_na_biblioteca, ler_da_biblioteca, identidade_do_github,
    obter_token,
)

CHAVE_PRIVADA = "chave-das-fotos.pem"
CHAVE_PUBLICA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "foto-chave.json")
SITUACOES = {"devolucao": "Devolução", "fechado": "Fechado"}
# O celular manda a pasta da revenda ("" ou nada = Araguaina).
REVENDAS = {r.pasta: r.codigo for r in (ARAGUAINA, *OUTRAS)}
MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro")
POR_VEZ = 10  # ate' 1 MB cada
BANCO = "https://nehrokxgytzigccwmtru.supabase.co/functions/v1/banco"
MAXIMO = 200  # por execucao; o resto fica para a proxima
OAEP = padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None)


def obter_chave(token: str, biblioteca: str) -> rsa.RSAPrivateKey:
    try:
        return serialization.load_pem_private_key(ler_da_biblioteca(token, biblioteca, CHAVE_PRIVADA), None)
    except ArquivoNaoEncontrado:
        chave = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        gravar_na_biblioteca(token, biblioteca, CHAVE_PRIVADA, chave.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        return chave


def publicar_chave(chave: rsa.RSAPrivateKey, destino: str) -> None:
    """O workflow so' faz commit se o conteudo mudou."""
    publica = chave.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    with open(destino, "w", encoding="utf-8") as f:
        json.dump({"chave": base64.b64encode(publica).decode()}, f)
        f.write("\n")


def abrir_foto(chave: rsa.RSAPrivateKey, campos: dict) -> tuple[str, bytes]:
    """Caminho na biblioteca e JPEG. ValueError se nao for uma foto do aplicativo."""
    try:
        segredo, iv, conteudo = (base64.b64decode(campos[c]["bytesValue"]) for c in ("segredo", "iv", "conteudo"))
        claro = AESGCM(chave.decrypt(segredo, OAEP)).decrypt(iv, conteudo, None)
        fim = 4 + int.from_bytes(claro[:4], "big")
        dados, jpeg = json.loads(claro[4:fim]), claro[fim:]
        codigo = str(dados["codigo"])
        cliente = " ".join(re.sub(r"[^\w -]", " ", str(dados["cliente"])).split())[:60]
        quando = datetime.fromisoformat(dados["tirada_em"].replace("Z", "+00:00")).astimezone(BRASILIA)
        # Sem situacao: celular ainda com a versao que so' tinha Fechado.
        situacao = SITUACOES[dados.get("situacao", "fechado")]
        revenda = REVENDAS[dados.get("revenda") or ""]
        motorista = re.search(r"Motorista ([0-9]{1,6})$", dados["rota"].strip())
    except (KeyError, TypeError, AttributeError, OverflowError, InvalidTag) as exc:
        raise ValueError("foto invalida") from exc
    if not re.fullmatch(r"[0-9]{1,12}", codigo) or not jpeg.startswith(b"\xff\xd8\xff"):
        raise ValueError("foto invalida")
    # O dia e' o da foto: a carga costuma ser entregue depois da data da rota.
    nome = " - ".join([f"{codigo} {cliente}".strip(), f"Motorista {motorista[1]}" if motorista else "Sem motorista",
                       f"{quando:%Hh%Mm%S}", situacao])
    return f"{revenda}/GERAL/FOTOS/{MESES[quando.month - 1]} {quando.year}/{quando:%d-%m-%Y}/{nome}.jpg", jpeg


def buscar_fotos() -> list[dict]:
    return _consultar_marcacoes({"where": {"fieldFilter": {
        "field": {"fieldPath": "tipo"}, "op": "EQUAL", "value": {"stringValue": "foto"}}}, "limit": POR_VEZ})


def entrar_no_banco() -> dict:
    """Cabecalho que identifica o robo: as regras (firestore.rules) so' deixam ele apagar foto."""
    def enviar(url: str, dados: dict, etapa: str) -> dict:
        return json.loads(_abrir(urllib.request.Request(url, json.dumps(dados).encode(), {"Content-Type": "application/json"}), etapa))
    token = enviar(BANCO, {"github": identidade_do_github("rota-certa-banco")}, "Entrada no banco")["token"]
    if not token:  # o servico ainda nao foi ligado
        return {}
    url = f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithCustomToken?key={FIREBASE_CONFIG['apiKey']}"
    return {"Authorization": "Bearer " + enviar(url, {"token": token, "returnSecureToken": True}, "Entrada no Firebase")["idToken"]}


def apagar(doc: dict, entrada: dict) -> None:
    _abrir(urllib.request.Request(f"https://firestore.googleapis.com/v1/{doc['name']}", headers=entrada, method="DELETE"),
           "Apagar foto ja' gravada")


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("Fotos ainda nao liberadas (falta SP_LISTA_CONFIRMACOES).")
        return
    gravadas = invalidas = 0
    entrada = None
    try:
        token = obter_token()
        chave = obter_chave(token, biblioteca)
        publicar_chave(chave, CHAVE_PUBLICA)
        while gravadas + invalidas < MAXIMO and (docs := buscar_fotos()):
            entrada = entrar_no_banco() if entrada is None else entrada
            for doc in docs:
                try:
                    caminho, jpeg = abrir_foto(chave, doc["fields"])
                except ValueError:
                    invalidas += 1
                else:
                    gravar_na_biblioteca(token, biblioteca, caminho, jpeg)
                    gravadas += 1
                apagar(doc, entrada)
    except SharePointError as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    print(f"Fotos do local: {gravadas} gravada(s), {invalidas} descartada(s)")


if __name__ == "__main__":
    main()
