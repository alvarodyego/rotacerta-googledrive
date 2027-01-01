"""
Planilha para analisar os motoristas: resumo por motorista com periodo a'
escolha, as paradas e os clientes de cada rota, sempre com codigo, nome e
endereco do cliente. Quem grava e' registrar_paradas.py, em pasta so' da gestao.

O resumo e' de formulas, para a pessoa trocar as datas. O valor ja' vai
calculado para o mes inteiro, porque a previa do SharePoint e o modo protegido do
Excel nao recalculam.
"""
from __future__ import annotations

import io
from calendar import monthrange
from datetime import date, datetime, timedelta
from math import cos, hypot, radians

import xlsxwriter

CLIENTE, FORA = "No cliente", "Fora dos clientes"
ENTREGUE, DEVOLUCAO, FECHADO, SEM = "Entregue", "Devolução", "Voltar depois / Fechado", "Sem marcação"
LOCAL_SIM, LOCAL_JUNTO, LOCAL_NAO, LOCAL_SEM = ("Sim", "Junto com outra parada", "Não registrada", "Placa sem rastreador")
SEM_MOTORISTA = "Não informado"
NO_CLIENTE_M = 150    # o mesmo de registrar_paradas.py
MINIMO_CLIENTES = 5   # com menos, um cliente vizinho ja' confunde
DIAS_DE_ENTREGA = 5
# Com pedidos diferentes na mesma parada, vale o que ainda pede atencao.
ORDEM = (SEM, FECHADO, DEVOLUCAO, ENTREGUE)


def _data(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def clientes_das_rotas(entregas: list[dict], paradas: list[dict], desde: date) -> list[dict]:
    """Um cliente por rota, com a situacao e o tempo somado das paradas nele."""
    tempo: dict[tuple[str, str], list[int]] = {}
    junto: dict[tuple[str, str], tuple[str, str]] = {}  # placa e cliente -> ultimo dia e onde a parada foi contada
    com_rastreador = {p["Placa"] for p in paradas}
    for p in paradas:
        if p["Tipo"] != CLIENTE:
            continue
        tempo.setdefault((p["Romaneio"], p["CodigoCliente"]), []).append(int(p["Minutos"]))
        # O mesmo cliente em duas rotas abertas: a parada foi contada na mais nova.
        for codigo, onde in [(p["CodigoCliente"], f"Romaneio {p['Romaneio']}")] + [
                (c, p["CodigoCliente"]) for c in p["ClientesJunto"].split(" / ") if c]:
            junto[p["Placa"], codigo] = max(junto.get((p["Placa"], codigo), ("", "")), (p["Data"], onde))
    por_cliente: dict[tuple[str, str], dict] = {}
    for l in entregas:
        if l["EmRota"] != "Sim" or l["SituacaoRota"] == "Programada" or l["DataRota"] < desde.isoformat():
            continue
        c = por_cliente.setdefault((l["Romaneio"], l["CodigoCliente"]), {**l, "situacoes": set(), "pedidos": []})
        c["situacoes"].add(l["Situacao"])
        c["pedidos"].append(l["Pedido"])
    linhas = []
    for chave, c in por_cliente.items():
        minutos = tempo.get(chave, [])
        dia_junto, onde = junto.get((c["Placa"], c["CodigoCliente"]), ("", ""))
        if minutos:
            local = LOCAL_SIM
        elif dia_junto > c["DataRota"]:
            local = LOCAL_JUNTO
        else:
            local = LOCAL_NAO if c["Placa"] in com_rastreador else LOCAL_SEM
        linhas.append({**c, "Situacao": next((s for s in ORDEM if s in c["situacoes"]), SEM), "Local": local,
                       "Junto": onde if local == LOCAL_JUNTO else "",
                       "Minutos": sum(minutos) if minutos else None, "Visitas": len(minutos)})
    return sorted(linhas, key=lambda l: (l["DataRota"], l["Motorista"], l["Romaneio"], l["Cliente"]))


def conferir_placas(entregas: list[dict], paradas: list[dict], desde: date) -> list[dict]:
    """Cargas em que o caminhao dos Pedidos quase nao parou nos clientes e outro
    parou: a placa deve estar trocada, e as paradas contam para o motorista errado."""
    perto = lambda c, p: hypot((c[1] - p[1]) * cos(radians(c[0])), c[0] - p[0]) * 111195 <= NO_CLIENTE_M
    por_placa: dict[str, list[tuple[str, tuple[float, float]]]] = {}
    for p in paradas:
        if p["Tipo"] in (CLIENTE, FORA):
            por_placa.setdefault(p["Placa"], []).append((p["Data"], (float(p["Latitude"]), float(p["Longitude"]))))
    cargas: dict[str, dict] = {}
    for l in entregas:
        if l["EmRota"] == "Sim" and l["SituacaoRota"] != "Programada" and l["DataRota"] >= desde.isoformat() and l["Latitude"]:
            cargas.setdefault(l["Romaneio"], {**l, "lugares": {}})["lugares"][l["CodigoCliente"]] = (
                float(l["Latitude"]), float(l["Longitude"]))
    achados = []
    for c in cargas.values():
        n = len(c["lugares"])
        if n < MINIMO_CLIENTES or c["Placa"] not in por_placa:
            continue
        ate = (date.fromisoformat(c["DataRota"]) + timedelta(days=DIAS_DE_ENTREGA)).isoformat()
        parou = {placa: sum(any(perto(lugar, p) for d, p in lugares if c["DataRota"] < d <= ate) for lugar in c["lugares"].values())
                 for placa, lugares in por_placa.items()}
        outra = max((k for k in parou if k != c["Placa"]), key=parou.get, default="")
        if outra and parou[c["Placa"]] < 0.3 * n and parou[outra] >= 0.5 * n:
            achados.append({**c, "Clientes": n, "Parou": parou[c["Placa"]], "Outra": outra, "OutraParou": parou[outra]})
    return sorted(achados, key=lambda c: (c["DataRota"], c["Romaneio"]))


def montar_relatorio(mes: date, paradas: list[dict], entregas: list[dict], enderecos: dict[str, str],
                     inicio: date, entregas_desde: date, agora: datetime) -> bytes:
    do_mes = [p for p in paradas if p["Data"].startswith(f"{mes:%Y-%m}") and p["Tipo"] in (CLIENTE, FORA)]
    do_mes.sort(key=lambda p: (p["Data"], p["Motorista"], p["Chegada"]))
    clientes = clientes_das_rotas(entregas, paradas, entregas_desde)
    quem = lambda l: l["Motorista"] or SEM_MOTORISTA
    motoristas = sorted({quem(l) for l in do_mes + clientes}, key=lambda m: (not m[0].isdigit(), m))

    saida = io.BytesIO()
    livro = xlsxwriter.Workbook(saida, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    livro.set_calc_mode("auto")
    f = lambda **k: livro.add_format({"font_name": "Calibri", "font_size": 11, "valign": "vcenter", **k})
    titulo, nota = f(bold=True, font_size=16, font_color="#14532D"), f(font_color="#55625B", text_wrap=True, valign="top")
    topo = f(bold=True, bg_color="#14532D", font_color="#FFFFFF", text_wrap=True, border=1, border_color="#D9E0DC")
    texto, quebra, inteiro = f(), f(text_wrap=True), f(num_format="#,##0")
    media, data = f(num_format="#,##0.0"), f(num_format="dd/mm/yyyy", align="left")
    horas = f(num_format="[h]:mm")
    campo = f(num_format="dd/mm/yyyy", bg_color="#FFF7CC", border=1, align="center", bold=True)
    rotulo = f(bold=True, align="right")

    resumo = livro.add_worksheet("Resumo")
    folha_p, folha_c = livro.add_worksheet("Paradas"), livro.add_worksheet("Clientes da rota")
    folha_t = livro.add_worksheet("Conferir placa")
    ajuda = livro.add_worksheet("Como ler")

    def tabela(folha, colunas: list[tuple], linhas: list[list]) -> None:
        for c, (nome, largura, formato) in enumerate(colunas):
            folha.set_column(c, c, largura)
            folha.write_string(0, c, nome, topo)
            for n, linha in enumerate(linhas, start=1):
                valor = linha[c]
                if valor is None or valor == "":
                    continue
                if isinstance(valor, datetime):
                    folha.write_datetime(n, c, valor, formato)
                elif isinstance(valor, (int, float)):
                    folha.write_number(n, c, valor, formato)
                else:
                    folha.write_string(n, c, valor, formato)
        folha.set_row(0, 32)
        folha.freeze_panes(1, 0)
        folha.autofilter(0, 0, max(len(linhas), 1), len(colunas) - 1)
        folha.set_landscape()
        folha.set_paper(9)
        folha.fit_to_pages(1, 0)
        folha.repeat_rows(0)

    vistos: set[tuple[str, str]] = set()
    linhas_p = []
    for p in do_mes:
        dia_novo = (p["Data"], quem(p)) not in vistos
        vistos.add((p["Data"], quem(p)))
        linhas_p.append([_data(p["Data"]), quem(p), p["Placa"], p["Tipo"], p["CodigoCliente"], p["Cliente"], p["Endereco"],
                         p["Chegada"], p["Saida"], int(p["Minutos"]), int(p["MargemMin"]), p["Romaneio"],
                         p["ClientesJunto"], p["Observacao"], p["Fonte"], int(dia_novo)])
    tabela(folha_p, [("Data", 12, data), ("Motorista", 12, texto), ("Placa", 11, texto), ("Onde parou", 18, texto),
                     ("Código do cliente", 12, texto), ("Cliente", 28, texto), ("Endereço", 72, texto), ("Chegada", 9, texto),
                     ("Saída", 9, texto), ("Minutos parado", 10, inteiro), ("Margem (min)", 9, inteiro), ("Romaneio", 24, texto),
                     ("Outros clientes no mesmo ponto", 24, texto), ("Observação", 48, texto), ("De onde veio", 24, texto),
                     ("Dia", 6, inteiro)], linhas_p)
    folha_p.set_column(15, 15, 6, None, {"hidden": True})  # marca a primeira parada do motorista no dia

    linhas_c = [[_data(l["DataRota"]), quem(l), l["Placa"], l["Romaneio"], l["CodigoCliente"], l["Cliente"],
                 enderecos.get(l["CodigoCliente"], ""), ", ".join(l["pedidos"]), l["Situacao"], l["Local"], l["Minutos"],
                 l["Visitas"], l["Junto"]] for l in clientes]
    tabela(folha_c, [("Data da rota", 12, data), ("Motorista", 12, texto), ("Placa", 11, texto), ("Romaneio", 14, texto),
                     ("Código do cliente", 12, texto), ("Cliente", 28, texto), ("Endereço", 72, texto), ("Pedidos", 26, texto),
                     ("Situação marcada", 22, texto), ("Parada no local", 23, texto), ("Minutos parado", 10, inteiro),
                     ("Paradas", 9, inteiro), ("Contada em", 24, texto)], linhas_c)

    # A carga sai no dia seguinte: a da vespera do inicio ja' tem as paradas todas.
    trocadas = conferir_placas(entregas, paradas, inicio - timedelta(days=1))
    linhas_t = [[_data(c["DataRota"]), c["Romaneio"], quem(c), c["Placa"], c["Clientes"], c["Parou"], c["Outra"], c["OutraParou"]]
                for c in trocadas] or [[None, "Nenhuma carga para conferir", *[None] * 6]]
    tabela(folha_t, [("Data da rota", 12, data), ("Romaneio", 28, texto), ("Motorista nos Pedidos", 14, texto),
                     ("Placa nos Pedidos", 13, texto), ("Clientes na carga", 12, inteiro), ("Clientes em que essa placa parou", 18, inteiro),
                     ("Placa que deve ter feito a entrega", 20, texto), ("Clientes em que ela parou", 16, inteiro)], linhas_t)

    ultimo = mes.replace(day=monthrange(mes.year, mes.month)[1])
    resumo.write_string(0, 0, f"Motoristas: paradas e entregas de {mes:%m/%Y}", titulo)
    resumo.write_string(1, 0, f"Atualizado em {agora:%d/%m/%Y às %H:%M}. Troque as datas em amarelo para mudar o período.", f(font_color="#55625B"))
    if trocadas:
        n = len(trocadas)
        resumo.write_string(3, 0, f"Atenção: {n} carga{'s' if n > 1 else ''} com placa que parece trocada. Veja a aba Conferir placa antes de "
                            "avaliar o motorista.", f(bold=True, font_color="#B45309"))
    resumo.write_string(2, 0, "De", rotulo)
    resumo.write_datetime(2, 1, datetime(mes.year, mes.month, 1), campo)
    resumo.write_string(2, 2, "Até", rotulo)
    resumo.write_datetime(2, 3, datetime(ultimo.year, ultimo.month, ultimo.day), campo)

    if not motoristas:  # comeco do mes: o arquivo ja' existe, para o botao do painel achar
        resumo.write_string(6, 0, "Ainda sem paradas nem entregas neste mês.", f(font_color="#55625B"))

    fim_p, fim_c = len(linhas_p) + 1, len(linhas_c) + 1
    fim_p, fim_c = max(fim_p, 2), max(fim_c, 2)
    P = lambda col: f"Paradas!${col}$2:${col}${fim_p}"
    C = lambda col: f"'Clientes da rota'!${col}$2:${col}${fim_c}"
    grupos = [(1, 6, "Paradas (pela data da parada)"), (7, 13, "Entregas (pela data da rota)")]
    for a, b, nome in grupos:
        resumo.merge_range(4, a, 4, b, nome, f(bold=True, align="center", bg_color="#DCEBE1", border=1, border_color="#D9E0DC"))
    nomes = ["Motorista", "Dias com parada", "Paradas em cliente", "Tempo em clientes (h:min)", "Média por parada (min)",
             "Maior parada (min)", "Tempo parado fora dos clientes (h:min)", "Clientes na rota", "Entregue", "Devolução",
             "Voltar depois / Fechado", "Sem marcação", "% de devolução", "Entregue sem parada registrada"]
    for c, nome in enumerate(nomes):
        resumo.write_string(5, c, nome, topo)
    resumo.set_row(5, 64)
    resumo.set_column(0, 0, 16)
    resumo.set_column(1, len(nomes) - 1, 12.5)
    porcento = f(num_format="0.0%")
    for n, m in enumerate(motoristas):
        r = 7 + n
        pa = [l for l in linhas_p if l[1] == m]
        em = [l[9] for l in pa if l[3] == CLIENTE]
        cl = [l for l in linhas_c if l[1] == m]
        conta = lambda s: sum(l[8] == s for l in cl)
        crit_p = f'{P("B")},$A{r},{P("A")},">="&$B$3,{P("A")},"<="&$D$3'
        crit_c = f'{C("B")},$A{r},{C("A")},">="&$B$3,{C("A")},"<="&$D$3'
        so_cli = f'{crit_p},{P("D")},"{CLIENTE}"'
        resumo.write_string(r - 1, 0, m, texto)
        celulas = [
            (f'=SUMIFS({P("P")},{crit_p})', sum(l[15] for l in pa), inteiro),
            (f"=COUNTIFS({so_cli})", len(em), inteiro),
            (f'=SUMIFS({P("J")},{so_cli})/1440', sum(em) / 1440, horas),
            (f'=IFERROR(D{r}*1440/C{r},"")', sum(em) / len(em) if em else "", media),
            (f'=IF(C{r}=0,"",_xlfn.MAXIFS({P("J")},{so_cli}))', max(em, default=""), inteiro),
            (f'=SUMIFS({P("J")},{crit_p},{P("D")},"{FORA}")/1440', sum(l[9] for l in pa if l[3] == FORA) / 1440, horas),
            (f"=COUNTIFS({crit_c})", len(cl), inteiro),
            *((f'=COUNTIFS({crit_c},{C("I")},"{s}")', conta(s), inteiro) for s in (ENTREGUE, DEVOLUCAO, FECHADO, SEM)),
            (f'=IFERROR(J{r}/(I{r}+J{r}),"")', conta(DEVOLUCAO) / (conta(ENTREGUE) + conta(DEVOLUCAO))
             if conta(ENTREGUE) + conta(DEVOLUCAO) else "", porcento),
            (f'=COUNTIFS({crit_c},{C("I")},"{ENTREGUE}",{C("J")},"{LOCAL_NAO}")',
             sum(l[8] == ENTREGUE and l[9] == LOCAL_NAO for l in cl), inteiro),
        ]
        for c, (formula, valor, formato) in enumerate(celulas, start=1):
            resumo.write_formula(r - 1, c, formula, formato, valor)
    resumo.freeze_panes(6, 1)
    resumo.set_landscape()
    resumo.set_paper(9)
    resumo.fit_to_pages(1, 0)

    ajuda.set_column(0, 0, 110)
    for n, linha in enumerate((
            "O tempo é aproximado. A coluna Margem diz quantos minutos ele pode variar: com o histórico do rastreador a margem é pequena; "
            "com as posições de 10 em 10 minutos ela chega perto de 10 ou mais.",
            "No cliente: o caminhão ficou parado a até 150 metros do endereço cadastrado, por 3 minutos ou mais. Mede o caminhão, não a pessoa.",
            "Fora dos clientes: parado 10 minutos ou mais em outro lugar. Inclui almoço, posto, oficina e também cliente com a localização "
            "errada no cadastro. A Observação mostra o cliente mais perto.",
            "Não entram: paradas na distribuidora e o que aconteceu à noite: onde o caminhão dormiu e paradas que começaram entre 22h e 5h.",
            "Clientes vizinhos: quando há mais de um cliente no mesmo ponto, o tempo fica no mais perto e os outros aparecem como "
            "\"Junto com outra parada\", para não contar o tempo duas vezes.",
            "Entregue sem parada registrada: o motorista marcou Entregue, mas o rastreador não mostra o caminhão parado ali. É motivo para "
            "conferir, não prova: pode ser localização errada no cadastro, placa trocada no pedido ou entrega em outro dia.",
            "Caminhão com duas cargas no mesmo dia: a parada fora dos clientes fica com a carga do último cliente em que ele parou. Antes do "
            "primeiro cliente, com a carga desse primeiro.",
            "Conferir placa: cargas em que o caminhão dos Pedidos quase não parou nos clientes e outro caminhão parou em metade deles ou mais. "
            "Nelas, as paradas ficam com o motorista errado. Corrija com Trocar motorista ou placa, no painel do controlador.",
            "Uma rota pode levar 2 ou 3 dias. Por isso as paradas contam pela data em que aconteceram e as entregas pela data da rota.",
            f"Entregas e devoluções contam só nas rotas de {entregas_desde:%d/%m/%Y} em diante: as anteriores foram marcadas Entregue em lote, "
            "na implantação. As paradas delas aparecem normalmente.",
            f"Os tempos começam em {inicio:%d/%m/%Y}. Esta planilha é refeita pelo sistema a cada hora: para guardar anotações, salve uma cópia.")):
        ajuda.write_string(n, 0, linha, nota)
        ajuda.set_row(n, 34)
    livro.close()
    return saida.getvalue()
