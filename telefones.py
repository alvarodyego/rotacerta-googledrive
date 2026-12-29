"""
Telefones dos clientes nas telas dos motoristas.

O site e o repositorio sao publicos, entao os numeros saem daqui EMBARALHADOS
(AES-256-GCM). A chave nunca vai para o site, o repositorio ou o log: fica num
arquivo da biblioteca restrita Confirmacoes de Entrega, dentro de um link que
cada motorista abre uma vez e que guarda a chave so' no celular dele (vem
depois do "#", que o navegador nao manda para o site).

Para trocar a chave (celular perdido, motorista que saiu): apagar o arquivo da
biblioteca. O robo cria outra e refaz as rotas dos dias que ainda estao no
arquivo de pedidos; dias mais antigos continuam abrindo com a chave antiga.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, gravar_na_biblioteca, ler_da_biblioteca,
)

ARQUIVO_LINK = "LINK TELEFONES DOS CLIENTES.txt"
TAMANHO = 32  # todos os textos iguais, para nao mostrar quem tem dois numeros


def normalizar(texto: str) -> str:
    """"063-99999-0000" -> "5563999990000"; "" se nao der para ligar."""
    partes = texto.strip().split("-", 1)
    if len(partes) != 2:
        return ""
    # DDD com 3 digitos (639-...) e' erro de digitacao: valem os 2 primeiros.
    ddd = re.sub(r"\D", "", partes[0]).lstrip("0")[:2]
    numero = re.sub(r"\D", "", partes[1]).lstrip("0")
    if len(numero) == 8 and numero[0] in "6789":
        numero = "9" + numero  # celular cadastrado antes do nono digito
    if not re.fullmatch(r"[1-9]{2}", ddd) or not re.fullmatch(r"9[6-9]\d{7}|[2-5]\d{7}", numero):
        return ""
    if len(set(numero)) == 1:
        return ""
    return "55" + ddd + numero


def embaralhar(chave: bytes, codigo: str, telefones: list[str]) -> str:
    """O mesmo cliente com o mesmo telefone da' sempre o mesmo texto, para a
    tela so' avisar "rota atualizada" quando algo mudou de verdade."""
    texto = ",".join(telefones).ljust(TAMANHO).encode()
    chave_nonce = hmac.new(chave, b"nonce", hashlib.sha256).digest()
    nonce = hmac.new(chave_nonce, codigo.encode() + b"|" + texto, hashlib.sha256).digest()[:12]
    return base64.b64encode(nonce + AESGCM(chave).encrypt(nonce, texto, codigo.encode())).decode()


def montar_link(chave: bytes) -> str:
    dono, repo = os.environ["GITHUB_REPOSITORY"].split("/")
    codigo = base64.urlsafe_b64encode(chave).decode().rstrip("=")
    return f"https://{dono}.github.io/{repo}/index.html#clientes={codigo}"


def obter_chave(token: str) -> bytes | None:
    """A chave guardada no SharePoint; na primeira vez, cria. None se a
    biblioteca nao estiver configurada (as rotas saem sem telefone)."""
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        return None
    try:
        texto = ler_da_biblioteca(token, biblioteca, ARQUIVO_LINK).decode("utf-8", "replace")
    except ArquivoNaoEncontrado:
        chave = os.urandom(32)
        gravar_na_biblioteca(token, biblioteca, ARQUIVO_LINK, montar_link(chave).encode())
        return chave
    m = re.search(r"#clientes=([\w-]{43})(?![\w-])", texto)
    if not m:
        raise SharePointError(f"{ARQUIVO_LINK}: conteudo alterado. Apague o arquivo para o robo criar outro.")
    return base64.urlsafe_b64decode(m[1] + "=")
