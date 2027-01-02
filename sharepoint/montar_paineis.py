"""
Monta os paineis da gestao para abrirem dentro do SharePoint, na aba Rotas do
sistema de pedidos (pacote pedidos-og). Uso:

  cd sharepoint && npm ci && python montar_paineis.py <pasta de saida>

Sai um arquivo so', paineis-og.js, com os MESMOS paineis do site: o texto das
telas vem de site_generator.py e o codigo de docs/*.js. Nada e' copiado a mao.
Mudou o painel do site? Rode de novo e gere outro pacote.

O que muda em relacao ao site esta' em TROCAS: as rotas vem da pasta do
SharePoint (enviar_paineis.py), a chave dos caminhoes vem da pasta LOCALIZACAO
com a permissao de quem abriu, e o supervisor de vendas entra direto no painel
dele, sem nada de caminhao. Se um trecho esperado mudar de texto no site, a
montagem para com erro, em vez de sair um painel pela metade.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
DOCS = os.path.join(RAIZ, "docs")
sys.path.insert(0, RAIZ)

import site_generator as sg  # noqa: E402

CAMPOS = ("titulo_painel", "titulo_pagina", "data_atual_iso", "data_atual_br", "dia_banco", "hoje_rel", "manifest_rel",
          "historico_base_rel", "gerado_em", "numero_min", "numero_max", "rotas_json", "rotas_hoje_json", "origem_json", "itens")


class TrocaPerdida(SystemExit):
    pass


def ler(*partes: str) -> str:
    with open(os.path.join(*partes), encoding="utf-8") as f:
        return f.read()


def trocar(texto: str, antes: str, depois: str, vezes: int = 1) -> str:
    if texto.count(antes) != vezes:
        raise TrocaPerdida(f"Esperava {vezes} vez(es), achei {texto.count(antes)}: {antes[:90]!r}")
    return texto.replace(antes, depois)


def trocar_trecho(texto: str, inicio: str, fim: str, depois: str) -> str:
    """Troca do comeco de `inicio` ate' o fim de `fim`."""
    if texto.count(inicio) != 1 or fim not in texto.split(inicio)[1]:
        raise TrocaPerdida(f"Trecho nao encontrado: {inicio[:90]!r}")
    antes, resto = texto.split(inicio)
    return antes + depois + resto.split(fim, 1)[1]


def dado(nome: str, tipo: str) -> str:
    return "data:" + tipo + ";base64," + base64.b64encode(open(os.path.join(DOCS, "assets", nome), "rb").read()).decode()


# ---- codigo comum (docs/*.js) ----
def codigo_acesso() -> str:
    s = ler(DOCS, "acesso.js")
    s = trocar(s, "new URL('./', document.currentScript.src)", "new URL(__amb.raiz)")
    s = trocar(s, "const REVENDAS = [['', 'Araguaína'], ['guarai/', 'Guaraí'], ['araguatins/', 'Araguatins']];",
               "const REVENDAS = __amb.revendas;  // so' as que a conta le")
    s = trocar(s, "  const login = () => ler('acesso_login');", "  const login = () => __amb.preso === null ? ler('acesso_login') : null;")
    s = trocar(s, "  const presoEm = () => {\n", "  const presoEm = () => {\n    if (__amb.preso !== null) return __amb.preso;\n")
    s = trocar(s, "  const alcanca = qual => abre(qual) ||", "  const alcanca = qual => __amb.preso === null && (abre(qual) ||")
    s = trocar(s, "(sessionStorage.getItem(ANTIGA[qual][1]) || 'sim') !== 'sim';\n\n  const ehGestao",
               "(sessionStorage.getItem(ANTIGA[qual][1]) || 'sim') !== 'sim');\n\n  const ehGestao")
    # Quem le a pasta ja' acompanha as entregas: o painel de vendas abre sem codigo.
    s = trocar(s, "  function gestao(qual) {\n", "  function gestao(qual) {\n    if (qual === 'vendas') { mostrarRevendas(); fechar(); mostrarQuem(); return Promise.resolve(); }\n")
    s = trocar(s, "  if (!document.querySelector('link[href$=\"app.css\"]')) document.head.append(el('link', { rel: 'stylesheet', href: RAIZ + 'visual.css' }));\n", "")
    s = trocar(s, "    document.head.append(el('script', { src: RAIZ + 'painel.js' }));\n", "")
    s = trocar(s, "RAIZ + 'assets/logo-og.png'", "__amb.logo", 2)
    s = trocar(s, "document.referrer", "__amb.referrer", 2)  # o segundo e' da porta do site, que aqui nao roda
    # A tela do motorista abre no site, em outra aba: a daqui nao muda.
    s = trocar(s, "    motorista.addEventListener('click', () => sessionStorage.removeItem(TODAS));\n", "")
    s = trocar(s, "  function mostrarQuem() {\n    mostrarMenu();\n", "  function mostrarQuem() {\n    mostrarMenu();\n    __amb.aoMudar(ehGestao());\n")
    # As entregas abrem sem senha, e a entrada fica na tela da senha.
    s = trocar(s, "    form.append(erro);\n", "    const so = el('button', { type: 'button', className: 'outro', textContent: 'Ver só as entregas, sem senha' });\n"
               "    so.addEventListener('click', __amb.soEntregas);\n    form.append(so, erro);\n")
    s = trocar(s, "  return { icone, bonito,", "  return { ehGestao, icone, bonito,")
    return s


def codigo_caminhoes() -> str:
    s = ler(DOCS, "caminhoes.js")
    s = trocar_trecho(s, "  let chave = '';\n", "if (recebida) history.replaceState(null, '', location.pathname + location.search);\n",
                      "  // A chave vem da pasta LOCALIZACAO, com a permissao da conta que abriu.\n  let chave = __amb.chave;\n")
    s = trocar_trecho(s, "    const a = criar('a', 'Liberar este aparelho pelo SharePoint');\n", "' (só a gestão).');\n",
                      "    p.append('Ela só abre para a gerência, a diretoria e a administração. Se for o seu caso, feche e abra os painéis de novo.');\n")
    # O relatorio de la' vem pelo servico do site; aqui, do arquivo do SharePoint.
    s = trocar(s, "    if (window.Porta) pelaEntrada(mes, baixar, gaveta.querySelector('p'));\n", "")
    s = trocar_trecho(s, "  function pelaEntrada(mes, baixar, erro) {\n", "      baixando = false;\n    });\n  }\n", "")
    # O que so' vale na rota aberta pelo motorista, que aqui nao existe.
    s = trocar(s, "noPainel ? ORIGEM_GERAL : ORIGEM;", "ORIGEM_GERAL;")
    s = trocar_trecho(s, "    return noPainel ? gruposParaMapa(motoristaFiltroAtual())\n", "paradas: paradasEfetivas }];\n",
                      "    return gruposParaMapa(motoristaFiltroAtual());\n")
    s = trocar_trecho(s, "  const LIBERAR = '", "';\n", "")
    return s


# ---- telas (site_generator.py) ----
def separar(template: str) -> tuple[str, str, list[str]]:
    """(titulo, corpo, scripts da pagina), com os campos marcados como @@campo@@."""
    valores = {c: f"@@{c}@@" for c in CAMPOS}
    pagina = template.format(
        **valores, estilo="", icones="", raiz_rel="", site_rel="", marca=sg.MARCA, aviso_lista="", arquivo_destino="@@tela@@",
        firebase_config_json=json.dumps(sg.FIREBASE_CONFIG), firestore_colecao=sg.FIRESTORE_COLECAO_STATUS,
        firestore_colecao_ajustes=sg.FIRESTORE_COLECAO_AJUSTES, firestore_colecao_fim=sg.FIRESTORE_COLECAO_FIM,
        js_ajuste_rotas=sg._JS_AJUSTE_ROTAS_RENDERED)
    classe, corpo = re.search(r"<body([^>]*)>(.*)</body>", pagina, re.S).groups()
    scripts = re.findall(r"<script>(.*?)</script>", corpo, re.S)
    corpo = re.sub(r"<script.*?</script>\s*", "", corpo, flags=re.S)
    return classe, trocar(corpo, 'src="assets/logo-og.png"', 'src="@@logo@@"'), scripts


def codigo_da_tela(script: str, tela: str) -> str:
    s = script.replace("window.location", "location")
    for campo in re.findall(r"@@(\w+)@@", s):
        valor = f"__d.{campo}"
        if campo.endswith("_json") or campo.startswith("numero_"):
            s = s.replace(f"@@{campo}@@", valor)
        else:  # dentro de aspas: a frase inteira ou so' um pedaco dela
            s = s.replace(f"'@@{campo}@@'", valor).replace(f"@@{campo}@@", f"' + {valor} + '")
    if tela == "vendas":
        # O supervisor de vendas nao ve posicao nenhuma: o trecho nem vai no pacote.
        s = trocar_trecho(s, "liberado.then(() => Acesso.acompanharPosicoes(", "}));\n", "")
    return s


TELAS = {"index": sg._INDEX_TEMPLATE, "painel": sg._PAINEL_TEMPLATE, "vendas": sg._VENDAS_TEMPLATE,
         "admin": sg._ADMIN_TEMPLATE, "analista": sg._ANALISTA_TEMPLATE}


def funcao(tela: str, scripts: list[str], comum: dict[str, str]) -> str:
    partes = []
    if tela != "index":
        partes.append(comum["nomes"])
        partes.append("const mostrarNomesNoMapa = (...a) => window.mostrarNomesNoMapa(...a);")
        partes.append("const desenharCaminhoes = () => window.desenharCaminhoes();")
    partes += [comum["acesso"], "const Acesso = window.Acesso;", *(codigo_da_tela(s, tela) for s in scripts)]
    if tela in ("painel", "admin"):  # vendas e analista nao recebem nada de caminhao
        partes.append(comum["caminhoes"])
    partes.append("Acesso.ehGestao() ? Acesso.mostrarQuem() : location.replace('vendas.html');" if tela == "index" else comum["painel"])
    return f"export function {tela}(__amb, __d) {{\nconst {{ {', '.join(GLOBAIS)} }} = __amb.globais;\n(function () {{\n" + "\n;\n".join(partes) + "\n})();\n}\n"


# O que as telas usam do navegador. Cada uma roda na propria moldura: nada pode
# cair na pagina do SharePoint. eslint (conferir) acusa o que faltar aqui.
GLOBAIS = ("window", "document", "location", "history", "localStorage", "sessionStorage", "fetch", "firebase", "L",
           "addEventListener", "dispatchEvent", "setTimeout", "clearTimeout", "setInterval", "clearInterval", "matchMedia", "scrollTo",
           "confirm", "alert", "Event", "CustomEvent", "MutationObserver", "ResizeObserver", "Option", "DOMParser")


def main(saida: str) -> None:
    comum = {"acesso": codigo_acesso(), "caminhoes": codigo_caminhoes(), "painel": ler(DOCS, "painel.js"), "nomes": ler(DOCS, "nomes-no-mapa.js")}
    funcoes, telas = [], {}
    for tela, template in TELAS.items():
        classe, corpo, scripts = separar(template)
        if tela == "vendas":  # no celular nao cabe ao lado do Voltar e da logo
            corpo = trocar(corpo, " &middot; somente acompanhamento", "")
        telas[tela] = {"classe": "bloqueado" if "bloqueado" in classe else "", "corpo": corpo}
        funcoes.append(funcao(tela, scripts, comum))
    vendas = funcoes[2]
    for proibido in ("/functions/v1/posicoes", "x-chave", "acesso_caminhoes"):
        if proibido in vendas:
            raise TrocaPerdida(f"O painel de vendas ficou com codigo de caminhao: {proibido}")
    fonte = dado("inter.woff2", "font/woff2")
    visual = trocar(ler(DOCS, "visual.css"), "url(assets/inter.woff2)", f"url({fonte})")
    leaflet = ler(AQUI, "node_modules", "leaflet", "dist", "leaflet-src.js")
    gerado = os.path.join(AQUI, "gerado")
    os.makedirs(gerado, exist_ok=True)
    with open(os.path.join(gerado, "telas.js"), "w", encoding="utf-8") as f:
        f.write("// GERADO por montar_paineis.py. Nao editar aqui.\n")
        for nome, valor in (("TELAS", telas), ("ESTILO", sg._ESTILO), ("VISUAL", visual),
                            ("APP_CSS", re.sub(r"@import[^;]*;", "", ler(DOCS, "app.css"))),
                            ("LEAFLET_CSS", ler(AQUI, "node_modules", "leaflet", "dist", "leaflet.css")),
                            ("LOGO", dado("logo-og.png", "image/png"))):
            f.write(f"export const {nome} = {json.dumps(valor, ensure_ascii=False)};\n")
        f.write("\n".join(funcoes))
        # O Leaflet pega document e window de quem o carrega: aqui, os da moldura.
        f.write("\nexport function criarLeaflet(window, document, navigator, setTimeout, clearTimeout) {\n"
                "const { Element, Image, MouseEvent, HTMLLabelElement, HTMLInputElement, HTMLSelectElement } = window, self = window, define = undefined;\n"
                "const exports = {}, module = { exports };\n(function () {\n" + leaflet + "\n}).call(window);\nreturn exports;\n}\n")
    binarios = os.path.join(AQUI, "node_modules", ".bin")
    subprocess.run([os.path.join(binarios, "eslint"), "gerado/telas.js", "moldura.js"], cwd=AQUI, check=True)
    subprocess.run([os.path.join(binarios, "esbuild"), "moldura.js", "--bundle", "--minify", "--format=esm", "--target=es2020", "--charset=utf8",
                    "--legal-comments=none", "--outfile=" + os.path.join(os.path.abspath(saida), "paineis-og.js")], cwd=AQUI, check=True)


if __name__ == "__main__":
    main(sys.argv[1])
