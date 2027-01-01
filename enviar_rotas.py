"""
Entrega ao servico "rotas" (supabase/rotas) as paginas que o robo montou. Elas
nao vao para o repositorio nem para o site, que sao publicos: o site tem so' a
porta (docs/porta.js), que pede a pagina depois do login.

Cada grupo (a tela inicial de uma revenda, ou um dia) e' trocado inteiro.
O log e' publico: imprime so' totais.

Uso a' mao: python enviar_rotas.py <pasta com as paginas>
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.request

from revendas import ARAGUAINA, OUTRAS, Revenda
from sharepoint_client import SharePointError, _abrir, identidade_do_github

SERVICO = "https://nehrokxgytzigccwmtru.supabase.co/functions/v1/rotas?forceFunctionRegion=sa-east-1"
PUBLICO = "rota-certa-banco"
TELAS = ("index", "painel", "vendas", "analista", "admin")
_LISTA = re.compile(r'(<ul class="lista-rotas">\s*)(.*?)(\s*</ul>)', re.S)
_AVISO = re.compile(r'<div class="aviso-linha-reta">.*?</div>\n?', re.S)


class PaginaInesperada(ValueError):
    pass


def _ler(caminho: str) -> str:
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def dividir_lista(pagina: str, rotas: dict[str, dict]) -> tuple[str, dict]:
    """Separa da lista do dia o que e' de cada rota e os avisos da gestao."""
    achado = _LISTA.search(pagina)
    if not achado:
        raise PaginaInesperada("Nao achei a lista de rotas.")
    itens = re.findall(r"<li\b.*?</li>", achado[2], re.S)
    paginas = [re.search(r'data-pagina="([^"]*)"', i)[1] for i in itens]
    if sorted(paginas) != sorted(rotas):
        raise PaginaInesperada("A lista nao bate com as rotas do painel.")
    partes = {"avisos": "".join(_AVISO.findall(pagina)),
              "itens": [{"html": i, "rota": rotas[p]} for i, p in zip(itens, paginas)]}
    casca = pagina[:achado.start(2)] + "<!--ITENS-->" + pagina[achado.end(2):]
    primeiro = _AVISO.search(casca)
    if primeiro:
        casca = _AVISO.sub("", casca[:primeiro.start()] + "<!--AVISOS-->" + casca[primeiro.start():])
    return casca, partes


def paginas_do_grupo(docs: str, grupo: str) -> list[dict]:
    base = os.path.join(docs, *grupo.split("/"))
    painel = _ler(os.path.join(base, "painel.html"))
    dia = re.search(r"const DATA_ISO = '(\d{4}-\d\d-\d\d)'", painel)
    banco = re.search(r"const DIA_BANCO = '([^']+)'", painel) or dia
    rotas = {r["pagina"]: {"id": r["id"], "exclusao": r.get("exclusao") or r["pagina"], "placa": r.get("veiculo") or "",
                           "motorista": str(r.get("motorista_numero") or "")}
             for r in json.loads(re.search(r"const ROTAS = ([^\n]*);\n", painel)[1])}
    arquivos = {n[:-5] for n in os.listdir(os.path.join(base, "rotas")) if n.endswith(".html")}
    if arquivos != set(rotas):
        raise PaginaInesperada("As paginas das rotas nao batem com o painel.")
    saida = []
    for tela in TELAS:
        pagina = _ler(os.path.join(base, tela + ".html"))
        item = {"caminho": f"{grupo}{tela}.html", "dia_banco": banco[1], "conteudo": pagina}
        if tela == "index":
            item["conteudo"], item["partes"] = dividir_lista(pagina, rotas)
        saida.append(item)
    for nome, rota in rotas.items():
        saida.append({"caminho": f"{grupo}rotas/{nome}.html", "dia_banco": banco[1], "rota": rota,
                      "conteudo": _ler(os.path.join(base, "rotas", nome + ".html"))})
    return saida


def _chamar(corpo: dict, o_que: str) -> dict:
    dados = json.dumps({"github": identidade_do_github(PUBLICO), **corpo}).encode()
    return json.loads(_abrir(urllib.request.Request(SERVICO, dados, {"Content-Type": "application/json"}), o_que))


def grupos(docs: str, revenda: Revenda) -> list[str]:
    """Os grupos com paginas montadas na pasta. A tela inicial vai por ultimo."""
    prefixo = revenda.pasta + "/" if revenda.pasta else ""
    historico = os.path.join(docs, revenda.pasta, "historico")
    dias = sorted(d for d in os.listdir(historico) if os.path.isfile(os.path.join(historico, d, "painel.html")))
    inicial = [prefixo] if os.path.isfile(os.path.join(docs, revenda.pasta, "painel.html")) else []
    return [f"{prefixo}historico/{d}/" for d in dias] + inicial


def enviar(docs: str, revenda: Revenda) -> int:
    """Manda o que foi montado agora. Devolve quantas paginas."""
    total = 0
    for grupo in grupos(docs, revenda):
        paginas = paginas_do_grupo(docs, grupo)
        _chamar({"grupo": grupo, "paginas": paginas}, "Enviar as rotas")
        total += len(paginas)
    return total


def baixar(grupo: str) -> dict[str, str]:
    """As paginas de um grupo que ja' estao no servico (caminho -> pagina)."""
    return _chamar({"grupo": grupo}, "Ler as rotas")["paginas"]


if __name__ == "__main__":
    try:
        for r in (ARAGUAINA, *OUTRAS):
            print(f"{r.nome}: {enviar(sys.argv[1], r)} paginas enviadas.")
    except (SharePointError, PaginaInesperada) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
