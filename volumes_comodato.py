"""
Quanto cada cliente comprou no mes anterior e no mes corrente, por produto da
ficha de Comodato (sistema de pedidos no SharePoint), nas tres revendas:

  <revenda>/<vendedor>/VOLUMES COMODATO.json -- so' os clientes daquele vendedor
  <revenda>/GERAL/VOLUMES COMODATO.json      -- todos, para supervisor e gestao

O vendedor nao le os arquivos de Pedidos, por isso o robo entrega o resumo na
pasta dele da biblioteca "Confirmacoes de Entrega" (ver enviar_confirmacoes.py).
O dono do cliente e' o Vend(1) do cadastro.

O que conta (pedido da empresa, 01/01/2027: o volume exato comprado no mes): item
de venda, com nota fiscal, sem cancelamento e ja' sem o que voltou. Bonificacao,
comodato e remessa ficam de fora. Pedido sem nota tambem: quase todo ele (98% em
12/2026) e' a copia de um pedido que saiu faturado com outro numero, e contar os
dois dobraria o volume. A unidade e' a caixa; no chope, o barril.

O log e' publico: imprime so' totais.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta

from pedidos_parser import OCORRENCIA_VENDA, PedidosError, _codigo_cliente, _ler_csv, _quantidade
from publicar_pedidos import BASE, BRASILIA
from revendas import ARAGUAINA, OUTRAS, Revenda
from sharepoint_client import (
    ArquivoNaoEncontrado, SharePointError, baixar, consultar, gravar_na_biblioteca, ler_da_biblioteca, obter_token,
)

COLUNAS = ("Cliente", "Canc", "Dt.Pedido", "Descr. Produto", "Qtd.CX Liq.", "Qtd.Un Liq.", "NF", "Ocorr", "QTD/UND")
CANCELADO = "009"
ARQUIVO = "VOLUMES COMODATO.json"
SEM_CARTEIRA = "999"  # clientes inativos: ficam so' no GERAL
FORMATO = 1  # mudar quando mudar a conta, para refazer tudo

# Os nomes sao os da ficha (CMD_PROD, em comodato-app.js): a tela procura por eles.
# (marca, variante, ml, embalagem) -> nome
CERVEJAS = {
    ("AMSTEL", "", 1000, "rgb"): "AMSTEL 1000ML (RGB)",
    ("GLACIAL", "", 600, "rgb"): "GLACIAL 600 ML (RGB)",
    ("DEVASSA", "", 600, "rgb"): "DEVASSA 600 ML (RGB)",
    ("HEINEKEN", "", 600, "rgb"): "HEINEKEN 600 ML (RGB)",
    ("AMSTEL", "", 600, "rgb"): "AMSTEL 600 ML (RGB)",
    ("AMSTEL", "", 300, "rgb"): "AMSTEL 300 ML (RGB)",
    ("SCHIN", "", 600, "rgb"): "SCHIN 600 ML (RGB)",
    ("HEINEKEN", "", 600, "ow"): "HEINEKEN 600 ML (OW)",
    ("BADEN", "CRISTAL", 600, "ow"): "BADEN CRISTAL 600ML (OW)",
    ("HEINEKEN", "", 350, "lata"): "HEINEKEN LT 350ML",
    ("HEINEKEN", "ZERO", 350, "lata"): "HEINEKEN LT ZERO 350ML",
    ("AMSTEL", "", 350, "lata"): "AMSTEL LT 350ML",
    ("GLACIAL", "", 350, "lata"): "GLACIAL LT 350ML",
    ("BADEN", "CRISTAL", 350, "lata"): "BADEN LT CRISTAL 350ML",
    ("HEINEKEN", "", 330, "ow"): "HEINEKEN LN 330ML",
    ("HEINEKEN", "ZERO", 330, "ow"): "HEINEKEN LN 0% 330ML",
    ("PRAYA", "", 330, "ow"): "PRAYA 330ML (LN)",
    ("AMSTEL", "", 275, "ow"): "AMSTEL 275ML (LN)",
    ("AMSTEL", "ULTRA", 275, "ow"): "AMSTEL 275ML (LN)",  # a unica Amstel de 275 ml vendida em 2026
    ("HEINEKEN", "", 250, "ow"): "HEINEKEN LN 250ML",
    ("HEINEKEN", "", 269, "lata"): "HEINEKEN LT 269ML",
    ("AMSTEL", "ULTRA", 269, "lata"): "AMSTEL ULTRA LT 269 ML",
    ("AMSTEL", "", 269, "lata"): "AMSTEL LT 269 ML",
}
RETORNAVEIS = {(1000, 12), (600, 24), (300, 24)}  # (ml, garrafas na caixa)


def produto_da_ficha(descricao: str, na_caixa: int) -> str:
    """Nome do produto na ficha, pela descricao do ERP; "" se a ficha nao tem."""
    d = re.sub(r"\s+", " ", descricao.upper()).strip()
    if " FYS " in f" {d} ":
        return "FYS (REFRIGERANTE)"
    if " SKINKA " in f" {d} ":
        return "SKINKA (SUCO)"
    if d.startswith("AGUA "):
        return "ÁGUA (C/ GÁS)" if "C/GAS" in d else "ÁGUA (S/ GÁS)" if "S/GAS" in d else ""
    if not d.startswith(("CERV ", "CHOP ", "DRAFT ")):
        return ""
    zero = "0,0%" in d
    d = d.replace("0,0%", "")
    marca = next((m for m in ("HEINEKEN", "AMSTEL", "DEVASSA", "GLACIAL", "SCHIN", "BADEN", "PRAYA") if f" {m} " in d), "")
    medida = re.search(r"(\d+(?:,\d+)?)(?=L|GFA)", d)
    if not marca or not medida:
        return ""
    ml = round(float(medida.group(1).replace(",", ".")) * 1000)
    variante = "ZERO" if zero else "ULTRA" if re.search(r" ULT(RA)? ", d) else "CRISTAL" if re.search(r" PILS?CRIST", d) else ""
    if marca == "BADEN" and not variante:
        return ""  # Witbier e IPA
    if not d.startswith("CERV "):  # barril de 30 ou 50 litros; o de 5 litros e' descartavel e nao esta' na ficha
        return f"DRAFT {marca} (CHOPP)" if marca in ("AMSTEL", "HEINEKEN") and not variante and ml >= 30000 else ""
    embalagem = "lata" if re.search(r"\d+,\d+LT", d) else "rgb" if (ml, na_caixa) in RETORNAVEIS else "ow"
    return CERVEJAS.get((marca, variante, ml, embalagem), "")


def somar(texto: str, mes: date) -> dict:
    """O mes de um arquivo de Pedidos: {"ate": ultimo dia com venda, "clientes":
    {codigo: {produto da ficha: caixas}}, "fora": caixas de produto que a ficha nao tem}."""
    cab, linhas = _ler_csv(texto, COLUNAS, "Arquivo de pedidos (volumes)")
    ix = [cab.index(nome) for nome in COLUNAS]
    clientes: dict[str, dict[str, float]] = {}
    ate, fora = "", 0.0
    for linha in linhas:
        cliente, canc, data, descricao, caixas, unidades, nota, ocorrencia, na_caixa = (linha[i].strip() for i in ix)
        if ocorrencia != OCORRENCIA_VENDA or canc == CANCELADO or not nota.strip("0"):
            continue
        try:
            dia = datetime.strptime(data, "%d/%m/%Y").date()
        except ValueError:
            continue
        if (dia.year, dia.month) != (mes.year, mes.month):
            continue
        ate = max(ate, dia.isoformat())
        cabem = int(_quantidade(na_caixa)) or 1
        quantidade = _quantidade(caixas) + _quantidade(unidades) / cabem
        if not quantidade:
            continue  # voltou tudo
        produto = produto_da_ficha(descricao, cabem)
        if not produto:
            fora += quantidade
            continue
        do_cliente = clientes.setdefault(_codigo_cliente(cliente), {})
        do_cliente[produto] = do_cliente.get(produto, 0) + quantidade
    return {"ate": ate, "fora": round(fora, 2),
            "clientes": {c: {p: round(q, 2) for p, q in sorted(v.items())} for c, v in sorted(clientes.items())}}


def carteiras(texto_clientes: str) -> dict[str, str]:
    """Codigo do cliente -> vendedor titular."""
    colunas = ("Regiao", "Numero", "Vend(1)")
    cab, linhas = _ler_csv(texto_clientes, colunas, "Base de clientes")
    regiao, numero, vendedor = (cab.index(c) for c in colunas)
    return {l[regiao].strip().zfill(4) + l[numero].strip().zfill(4): l[vendedor].strip().lstrip("0") for l in linhas}


def montar_arquivos(revenda: str, meses: dict[str, dict], donos: dict[str, str]) -> dict[str, bytes]:
    """Caminho na biblioteca -> conteudo. "carteira" diz de quem o arquivo fala:
    sem ela, a tela mostraria zero para o cliente de outro vendedor."""
    todos = set(donos).union(*(m["clientes"] for m in meses.values()))
    grupos = {"GERAL": sorted(todos)}
    for cliente, vendedor in sorted(donos.items()):
        if vendedor.isdigit() and vendedor != SEM_CARTEIRA:
            grupos.setdefault(vendedor, []).append(cliente)
    arquivos = {}
    for pasta, carteira in grupos.items():
        dentro = set(carteira)
        corpo = {"carteira": carteira, "meses": {
            mes: {"ate": m["ate"], "clientes": {c: v for c, v in m["clientes"].items() if c in dentro}}
            for mes, m in sorted(meses.items())}}
        arquivos[f"{revenda}/{pasta}/{ARQUIVO}"] = json.dumps(corpo, ensure_ascii=False, separators=(",", ":")).encode()
    return arquivos


def localizar(token: str, revenda: str, mes: date) -> tuple[str, str] | None:
    """Caminho e versao do arquivo do mes. Mes fechado costuma ir para Historico."""
    for pasta in ("Pedidos", "Pedidos/Historico"):
        caminho = f"{BASE}/{pasta}/PEDIDOS {revenda} {mes:%m%Y}.CSV"
        try:
            return caminho, consultar(token, caminho)
        except ArquivoNaoEncontrado:
            continue
    return None


def enviar_revenda(token: str, biblioteca: str, revenda: Revenda, hoje: date) -> str:
    controle_em = f"controle-volumes {revenda.codigo}.json"
    try:
        controle = json.loads(ler_da_biblioteca(token, biblioteca, controle_em))
    except ArquivoNaoEncontrado:
        controle = {}
    base = f"{BASE}/Base Clientes/CLIENTES {revenda.codigo}.CSV"
    corrente = hoje.replace(day=1)
    procurados = (corrente - timedelta(days=1)).replace(day=1), corrente
    versoes, achados = {"base": consultar(token, base)}, {}
    for mes in procurados:
        achado = localizar(token, revenda.codigo, mes)
        if achado:
            achados[mes] = achado
            versoes[f"{mes:%Y-%m}"] = list(achado)
    antes = controle.get("meses", {}) if controle.get("formato") == FORMATO else {}
    # O arquivo do mes anterior pode sair da pasta: vale o que ja' tinha sido lido.
    guardados = {m: antes[m] for m in (f"{d:%Y-%m}" for d in procurados) if m in antes and m not in versoes}
    agora = {"formato": FORMATO, "versoes": versoes, "mes": f"{corrente:%Y-%m}"}
    if all(controle.get(k) == v for k, v in agora.items()):
        return "nada novo."
    meses = dict(guardados)
    for mes, (caminho, _) in achados.items():
        meses[f"{mes:%Y-%m}"] = somar(baixar(token, caminho)[0].decode("latin-1"), mes)
    donos = carteiras(baixar(token, base)[0].decode("latin-1"))
    assinaturas, gravados = {}, 0
    for caminho, conteudo in montar_arquivos(revenda.codigo, meses, donos).items():
        assinaturas[caminho] = hashlib.sha256(conteudo).hexdigest()
        if controle.get("arquivos", {}).get(caminho) != assinaturas[caminho]:
            gravar_na_biblioteca(token, biblioteca, caminho, conteudo)
            gravados += 1
    # Por ultimo: se algo falhar antes, a proxima execucao refaz.
    gravar_na_biblioteca(token, biblioteca, controle_em, json.dumps(
        {**agora, "meses": meses, "arquivos": assinaturas}, ensure_ascii=False).encode())
    resumo = ", ".join(f"{m} com {len(v['clientes'])} clientes" for m, v in sorted(meses.items())) or "nenhum mes"
    return f"{resumo}; {gravados} arquivo(s) gravado(s)"


def main() -> None:
    biblioteca = os.environ.get("SP_LISTA_CONFIRMACOES", "").strip()
    if not biblioteca:
        print("Volumes do comodato: falta SP_LISTA_CONFIRMACOES.")
        return
    try:
        token = obter_token()
    except SharePointError as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    falhas = []
    for revenda in (ARAGUAINA, *OUTRAS):
        try:
            print(f"Volumes do comodato, {revenda.nome}: {enviar_revenda(token, biblioteca, revenda, datetime.now(BRASILIA).date())}")
        except Exception as exc:  # noqa: BLE001
            # So' o tipo dos erros inesperados: o log e' publico.
            texto = str(exc) if isinstance(exc, (SharePointError, PedidosError)) else type(exc).__name__
            falhas.append(f"{revenda.nome}: {texto}")
    if falhas:
        sys.exit("NAO DEU CERTO: " + "; ".join(falhas))


if __name__ == "__main__":
    main()
