"""
Grava na biblioteca "Confirmacoes de Entrega" do SharePoint as rotas que os
paineis da gestao mostram la' dentro (aba Rotas do sistema de pedidos):

  <revenda>/GERAL/ROTAS/DIAS.json          -- os dias que existem e qual e' o da tela inicial
  <revenda>/GERAL/ROTAS/<aaaa-mm-dd>.json  -- as rotas do dia

Le as paginas ja' publicadas em docs/, e nao os Pedidos: assim os paineis do
SharePoint e os do site mostram sempre a mesma coisa, nos dias antigos tambem.
Quem ve e' decidido pela permissao da pasta. Aqui nao entra nada de caminhao:
a posicao segue so' em LOCALIZACAO, que o supervisor de vendas nao le.

So' sobe o dia que mudou (resumo guardado no proprio DIAS.json). O log e'
publico: imprime so' totais.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

from revendas import ARAGUAINA, OUTRAS, Revenda
from sharepoint_client import ArquivoNaoEncontrado, SharePointError, gravar_na_biblioteca, ler_da_biblioteca, obter_token

DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
FORMATO = 1  # mudar quando mudar o conteudo dos arquivos, para regravar tudo


class PaginaInesperada(ValueError):
    pass


def _ler(*partes: str) -> str:
    with open(os.path.join(*partes), encoding="utf-8") as f:
        return f.read()


def _achar(padrao: str, pagina: str, o_que: str) -> str:
    achado = re.search(padrao, pagina, re.S)
    if not achado:
        raise PaginaInesperada(f"Nao achei {o_que} na pagina do site.")
    return achado[1]


def dia_da_tela_inicial(pasta: str) -> str:
    return _achar(r"const DATA_ISO = '(\d{4}-\d\d-\d\d)'", _ler(pasta, "painel.html"), "a data")


def rotas_do_dia(pasta: str, dia: str) -> dict:
    """O que as paginas do dia trazem, sem o desenho da tela."""
    base = os.path.join(pasta, "historico", dia)
    painel = _ler(base, "painel.html")
    rotas = json.loads(_achar(r"const ROTAS = ([^\n]*);\n", painel, "as rotas"))
    banco = re.search(r"const DIA_BANCO = '([^']+)'", painel)
    enderecos = {}
    for rota in rotas:
        # As paginas antigas usam a pagina como chave da exclusao.
        rota.setdefault("exclusao", rota["pagina"])
        paradas = json.loads(_achar(r"const PARADAS = ([^\n]*);\n", _ler(base, "rotas", rota["pagina"] + ".html"), "as paradas"))
        enderecos[rota["pagina"]] = {p["codigo"]: p.get("endereco") or "" for p in paradas}
    return {
        "formato": FORMATO,
        "data": dia,
        "dia_banco": banco[1] if banco else dia,
        "origem": json.loads(_achar(r"const ORIGEM_GERAL = ([^\n]*);\n", painel, "a saida")),
        "rotas": rotas,
        "lista": _achar(r'<ul class="lista-rotas">(.*?)</ul>', _ler(base, "index.html"), "a lista de rotas").strip(),
        "enderecos": enderecos,
    }


def _json(dados) -> bytes:
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def enviar(token: str, biblioteca: str, revenda: Revenda, docs: str = DOCS) -> tuple[int, int]:
    """Devolve (dias gravados, dias no total)."""
    pasta = os.path.join(docs, revenda.pasta)
    destino = f"{revenda.codigo}/GERAL/ROTAS"
    try:
        antes = json.loads(ler_da_biblioteca(token, biblioteca, f"{destino}/DIAS.json"))
    except ArquivoNaoEncontrado:
        antes = {}
    resumos = {d["data"]: d["resumo"] for d in antes.get("dias", [])}

    dias, gravados = [], 0
    for dia in json.loads(_ler(pasta, "historico", "manifest.json")):
        conteudo = _json(rotas_do_dia(pasta, dia["data"]))
        resumo = hashlib.sha256(conteudo).hexdigest()[:16]
        if resumos.get(dia["data"]) != resumo:
            gravar_na_biblioteca(token, biblioteca, f"{destino}/{dia['data']}.json", conteudo)
            gravados += 1
        dias.append({**dia, "resumo": resumo})
    agora = {
        "formato": FORMATO,
        "revenda": revenda.nome,
        "inicial": dia_da_tela_inicial(pasta),
        "motorista_min": revenda.motorista_min,
        "motorista_max": revenda.motorista_max,
        "dias": dias,
    }
    # Por ultimo: a tela so' conhece o dia novo depois de ele estar gravado.
    if agora != antes:
        gravar_na_biblioteca(token, biblioteca, f"{destino}/DIAS.json", _json(agora))
    return gravados, len(dias)


def main() -> int:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("ERRO: falta o Secret SP_LISTA_CONFIRMACOES.", file=sys.stderr)
        return 1
    falhou = False
    try:
        token = obter_token()
    except SharePointError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    for revenda in (ARAGUAINA, *OUTRAS):
        try:
            gravados, total = enviar(token, biblioteca, revenda)
            print(f"Paineis {revenda.codigo}: {gravados} dia(s) gravado(s), {total} no total.")
        except (SharePointError, PaginaInesperada, OSError, KeyError, ValueError) as exc:
            # Uma revenda com problema nao para as outras. KeyError e ValueError
            # podem trazer dado do cliente: so' o tipo vai para o log.
            texto = exc if isinstance(exc, (SharePointError, PaginaInesperada)) else type(exc).__name__
            print(f"ERRO: paineis {revenda.codigo}: {texto}", file=sys.stderr)
            falhou = True
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
