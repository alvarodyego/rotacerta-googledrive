"""
Leitura de arquivos do SharePoint pela API Microsoft Graph, de dentro do
GitHub Actions, sem usuario logado e SEM SENHA GUARDADA: o GitHub emite um
token de identidade para esta execucao e a Microsoft o troca por um token de
acesso (credencial federada do aplicativo no Entra).

O aplicativo tem so' a permissao Sites.Selected, com leitura em um unico site.

Variaveis de ambiente:
  MS_TENANT_ID, MS_CLIENT_ID -- identificacao da empresa e do aplicativo.
  SP_SITE_ID                 -- site do SharePoint.
  ACTIONS_ID_TOKEN_REQUEST_URL / _TOKEN -- o GitHub preenche sozinho quando o
      workflow tem "permissions: id-token: write".
"""
from __future__ import annotations

import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

GRAPH = "https://graph.microsoft.com/v1.0"
PUBLICO = "api://AzureADTokenExchange"
TIMEOUT = 60
ESPERAS = (2, 8)  # segundos antes de cada nova tentativa, quando a falha e' passageira
PASSAGEIRAS = (408, 429, 500, 502, 503, 504)


class SharePointError(RuntimeError):
    pass


class ArquivoNaoEncontrado(SharePointError):
    pass


def _env(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise SharePointError(f"{nome} nao configurado (ver README.md).")
    return valor


def _abrir(req: urllib.request.Request, etapa: str) -> bytes:
    """Tudo o que passa por aqui pode ser repetido sem efeito dobrado: leitura,
    gravacao do arquivo inteiro, exclusao e pedido de token."""
    for espera in ESPERAS:
        try:
            return _tentar(req, etapa)
        except _Passageira as exc:
            time.sleep(max(espera, exc.espera))
    return _tentar(req, etapa)


class _Passageira(SharePointError):
    def __init__(self, mensagem: str, espera: int = 0):
        super().__init__(mensagem)
        self.espera = espera


def _tentar(req: urllib.request.Request, etapa: str) -> bytes:
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.read()
    except urllib.error.HTTPError as exc:
        # So' o codigo do erro: o corpo pode trazer dados da empresa e o log
        # deste repositorio e' publico.
        try:
            corpo = json.loads(exc.read())
            erro = corpo.get("error")
            codigo = erro.get("code") if isinstance(erro, dict) else erro
            codigo = f"{codigo} {corpo.get('error_codes', '')}".strip()
        except (ValueError, AttributeError):
            codigo = ""
        if exc.code in PASSAGEIRAS:
            pedida = exc.headers.get("Retry-After") or ""
            raise _Passageira(f"{etapa}: HTTP {exc.code} {codigo}".strip(),
                              min(int(pedida), 30) if pedida.isdigit() else 0) from None
        classe = ArquivoNaoEncontrado if codigo.startswith("itemNotFound") else SharePointError
        raise classe(f"{etapa}: HTTP {exc.code} {codigo}".strip()) from None
    except urllib.error.URLError as exc:
        raise _Passageira(f"{etapa}: {exc.reason}") from None
    except (OSError, http.client.HTTPException) as exc:  # a conexao caiu no meio da resposta
        raise _Passageira(f"{etapa}: {type(exc).__name__}") from None


def identidade_do_github(publico: str) -> str:
    url = _env("ACTIONS_ID_TOKEN_REQUEST_URL") + "&audience=" + urllib.parse.quote(publico, safe="")
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _env("ACTIONS_ID_TOKEN_REQUEST_TOKEN")})
    return json.loads(_abrir(req, "Identidade do GitHub"))["value"]


def obter_token() -> str:
    identidade = identidade_do_github(PUBLICO)
    dados = urllib.parse.urlencode({
        "client_id": _env("MS_CLIENT_ID"),
        "scope": "https://graph.microsoft.com/.default",
        "grant_type": "client_credentials",
        "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
        "client_assertion": identidade,
    }).encode()
    url = f"https://login.microsoftonline.com/{_env('MS_TENANT_ID')}/oauth2/v2.0/token"
    return json.loads(_abrir(urllib.request.Request(url, data=dados), "Entrada na Microsoft"))["access_token"]


def _item(token: str, caminho: str) -> dict:
    url = f"{GRAPH}/sites/{_env('SP_SITE_ID')}/drive/root:/{urllib.parse.quote(caminho)}"
    nome = caminho.rsplit("/", 1)[-1]
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    return json.loads(_abrir(req, f"Localizar {nome}"))


def consultar(token: str, caminho: str) -> str:
    """So' a data de alteracao, sem baixar o arquivo."""
    return _item(token, caminho)["lastModifiedDateTime"]


def baixar(token: str, caminho: str) -> tuple[bytes, str]:
    """Conteudo e data de alteracao de um arquivo da biblioteca Documentos.
    `caminho` e' relativo a' raiz da biblioteca."""
    nome = caminho.rsplit("/", 1)[-1]
    item = _item(token, caminho)
    # Link temporario ja' autorizado: o token nao deve ir junto.
    link = item.get("@microsoft.graph.downloadUrl")
    if not link:
        raise SharePointError(f"Baixar {nome}: a Microsoft nao devolveu o link.")
    return _abrir(urllib.request.Request(link), f"Baixar {nome}"), item["lastModifiedDateTime"]


def ler_lista(token: str, lista: str, colunas: tuple[str, ...]) -> list[dict]:
    """Itens de uma lista do site (pelo titulo), so' com as colunas pedidas."""
    url = (f"{GRAPH}/sites/{_env('SP_SITE_ID')}/lists/{urllib.parse.quote(lista)}/items"
           f"?$expand=fields($select={','.join(colunas)})&$top=500")
    itens = []
    while url:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
        pagina = json.loads(_abrir(req, f"Ler a lista {lista}"))
        itens += [i.get("fields", {}) for i in pagina["value"]]
        url = pagina.get("@odata.nextLink")
    return itens


def _na_biblioteca(biblioteca: str, caminho: str) -> str:
    return (f"{GRAPH}/sites/{_env('SP_SITE_ID')}/lists/{biblioteca}/drive/root:/"
            f"{urllib.parse.quote(caminho)}:/content")


def ler_da_biblioteca(token: str, biblioteca: str, caminho: str) -> bytes:
    req = urllib.request.Request(_na_biblioteca(biblioteca, caminho))
    # Nao segue junto no redirecionamento para o link temporario.
    req.add_unredirected_header("Authorization", "Bearer " + token)
    return _abrir(req, "Ler da biblioteca")


def gravar_na_biblioteca(token: str, biblioteca: str, caminho: str, conteudo: bytes) -> None:
    """Cria ou substitui um arquivo (ate' 250 MB); as pastas nascem sozinhas."""
    req = urllib.request.Request(_na_biblioteca(biblioteca, caminho), data=conteudo, method="PUT", headers={
        "Authorization": "Bearer " + token, "Content-Type": "application/octet-stream"})
    _abrir(req, "Gravar na biblioteca")
