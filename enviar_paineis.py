"""
Grava na biblioteca "Confirmacoes de Entrega" do SharePoint as rotas que os
paineis da gestao mostram la' dentro (aba Rotas do sistema de pedidos):

  <revenda>/GERAL/ROTAS/DIAS.json          -- os dias que existem e qual e' o da tela inicial
  <revenda>/GERAL/ROTAS/<aaaa-mm-dd>.json  -- as rotas do dia

Le as paginas ja' publicadas, e nao os Pedidos: assim os paineis do SharePoint
e os do site mostram sempre a mesma coisa. As que o robo acabou de montar estao
na pasta PASTA; as outras, no servico das rotas (enviar_rotas.py). Dia que nao
foi refeito desde o ultimo envio nem e' lido.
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

from enviar_rotas import baixar
from publicar_pedidos import ARQUIVO_ESTADO, PASTA
from revendas import ARAGUAINA, OUTRAS, Revenda
from sharepoint_client import ArquivoNaoEncontrado, SharePointError, gravar_na_biblioteca, ler_da_biblioteca, obter_token

_REPO = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(_REPO, "docs")  # a lista dos dias
PAGINAS = os.path.join(_REPO, PASTA)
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


def garantir(paginas: str, grupo: str) -> str:
    """A pasta com as paginas do grupo, trazidas do servico se faltarem."""
    base = os.path.join(paginas, *grupo.split("/"))
    if not os.path.isfile(os.path.join(base, "painel.html")):
        do_servico = baixar(grupo)
        if f"{grupo}painel.html" not in do_servico:
            raise PaginaInesperada("Um dia da lista nao esta' no servico das rotas.")
        for caminho, pagina in do_servico.items():
            destino = os.path.join(paginas, *caminho.split("/"))
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            with open(destino, "w", encoding="utf-8") as f:
                f.write(pagina)
    return base


def dia_da_tela_inicial(estado: dict, revenda: Revenda) -> str:
    """O que o publicar_pedidos.py anotou ao trocar a tela inicial."""
    return (estado if revenda == ARAGUAINA else estado["revendas"][revenda.codigo])["inicial"]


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


def enviar(token: str, biblioteca: str, revenda: Revenda, estado: dict, docs: str = DOCS, paginas: str = PAGINAS) -> tuple[int, int]:
    """Devolve (dias gravados, dias no total)."""
    prefixo = revenda.pasta + "/" if revenda.pasta else ""
    pasta = os.path.join(paginas, revenda.pasta)
    destino = f"{revenda.codigo}/GERAL/ROTAS"
    try:
        antes = json.loads(ler_da_biblioteca(token, biblioteca, f"{destino}/DIAS.json"))
    except ArquivoNaoEncontrado:
        antes = {}
    enviados = {d["data"]: d for d in antes.get("dias", [])} if antes.get("formato") == FORMATO else {}

    dias, gravados = [], 0
    for dia in json.loads(_ler(docs, revenda.pasta, "historico", "manifest.json")):
        enviado = enviados.get(dia["data"], {})
        if {**dia, "resumo": enviado.get("resumo")} == enviado:
            dias.append(enviado)
            continue
        garantir(paginas, f"{prefixo}historico/{dia['data']}/")
        conteudo = _json(rotas_do_dia(pasta, dia["data"]))
        resumo = hashlib.sha256(conteudo).hexdigest()[:16]
        if enviado.get("resumo") != resumo:
            gravar_na_biblioteca(token, biblioteca, f"{destino}/{dia['data']}.json", conteudo)
            gravados += 1
        dias.append({**dia, "resumo": resumo})
    agora = {
        "formato": FORMATO,
        "revenda": revenda.nome,
        "inicial": dia_da_tela_inicial(estado, revenda),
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
    with open(os.path.join(_REPO, ARQUIVO_ESTADO), encoding="utf-8") as f:
        estado = json.load(f)
    try:
        token = obter_token()
    except SharePointError as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    for revenda in (ARAGUAINA, *OUTRAS):
        try:
            gravados, total = enviar(token, biblioteca, revenda, estado)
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
