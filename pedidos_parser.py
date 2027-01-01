"""
Monta as rotas do dia a partir dos arquivos de PEDIDOS e da base de CLIENTES
(CSV exportados do sistema da distribuidora), no lugar do rastro_rotas do
PathFind. O resultado tem o mesmo formato de parsing.parse_conteudo, entao
route_optimizer e site_generator funcionam sem mudanca.

Uma rota = um romaneio (a carga) na data do pedido. So' entram pedidos com
romaneio e placa: sem isso a carga ainda nao foi montada. O arquivo de
pedidos nao traz ordem de parada; ela e' calculada em route_optimizer.

As colunas sao achadas pelo NOME no cabecalho, nao pela posicao, para nao
quebrar em silencio se o relatorio ganhar uma coluna.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from math import dist
from statistics import median

from parsing import Entrega

COLUNAS_PEDIDOS = (
    "Pedido", "Romaneio", "Cliente", "Vendedor", "Placa", "Mot", "Ajud1", "Dt.Pedido", "NF", "Ocorr",
)
COLUNAS_ACERTO = ("Pedido", "Dt.Acerto", "Quant CX", "Quant UN", "Retorno CX", "Retorno UN")
COLUNAS_CLIENTES = ("Regiao", "Numero", "Sigla", "Razao Social", "Coorden-X", "Coorden-Y")
COLUNAS_TELEFONE = ("Fone(1)", "Fone(2)")  # CB e CC; sem elas a rota sai sem telefone

# Placas usadas so' para fechar carga no sistema, sem caminhao na rua (definido
# em 29/12/2026). O motorista 799 NAO entra aqui: as vezes ele faz rota.
PLACAS_IGNORADAS = frozenset({"CEV-1234", "XXX-4444", "QKA-BALC"})  # a ultima e' o balcao de Araguatins
# Placa que faz rota so' quando e' venda: comodato, remessa e outras operacoes
# lancadas nela nao saem para entrega (definido em 29/12/2026). A RAS-6161, de
# Guarai, e a QKA-2010, de Araguatins, seguem a mesma regra porque tem o mesmo
# uso nos Pedidos de dezembro de 2026: dezenas de cargas de uma parada so'.
PLACAS_SO_VENDA = frozenset({"OLL-3030", "RAS-6161", "QKA-2010"})
OCORRENCIA_VENDA = "001"
# Carga ignorada com tantas paradas parece rota de verdade lancada na placa
# errada (aconteceu em 15/12/2026, com 42 pedidos); quem chama deve avisar.
MINIMO_PARADAS_SUSPEITA = 10

# Tocantins e vizinhanca. Fora disso a coordenada foi digitada errada (ou
# esta' zerada) e levaria o caminhao, e o calculo da rota, para longe.
LAT_MIN, LAT_MAX = -13.5, -5.0
LON_MIN, LON_MAX = -51.0, -45.0
MINIMO_VIZINHOS = 3
MAXIMO_GRAUS = 0.3  # perto de 33 km do centro do municipio


class PedidosError(ValueError):
    """Arquivo fora do formato esperado."""


@dataclass
class Cliente:
    codigo: str
    nome: str
    endereco: str
    latitude: float | None
    longitude: float | None
    telefones: list[str] = field(default_factory=list)


@dataclass
class Carga:
    romaneio: str
    placa: str
    motorista: str
    ajudante: str
    entregas: list[Entrega] = field(default_factory=list)
    # Pedidos que estao na carga mas nao podem ir para o mapa.
    sem_coordenada: list[Entrega] = field(default_factory=list)
    vendedores: dict[str, str] = field(default_factory=dict)  # pedido -> vendedor
    pedidos: dict[str, list[str]] = field(default_factory=dict)  # cliente -> pedidos
    notas: dict[str, list[str]] = field(default_factory=dict)  # pedido -> notas
    com_venda: set[str] = field(default_factory=set)  # clientes com algum item de venda


def _ler_csv(texto: str, obrigatorias: tuple[str, ...], o_que: str) -> tuple[list[str], list[list[str]]]:
    linhas = list(csv.reader(texto.splitlines(), delimiter=";"))
    cabecalho = [c.strip() for c in linhas[0]] if linhas else []
    faltando = [c for c in obrigatorias if c not in cabecalho]
    if faltando:
        raise PedidosError(f"{o_que}: coluna(s) nao encontrada(s): {', '.join(faltando)}")
    # Linha menor que o cabecalho e' rodape ou linha cortada.
    return cabecalho, [l for l in linhas[1:] if len(l) >= len(cabecalho) - 1]


def _codigo_cliente(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def _coordenada(texto: str) -> float | None:
    try:
        return float(texto.strip().replace(",", "."))
    except ValueError:
        return None


def normalizar_telefone(texto: str) -> str:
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


def _recuperar_cortadas(clientes: dict[str, Cliente], cortadas: dict[str, tuple[float, float]],
                        municipios: dict[str, str]) -> None:
    """Na base de Araguatins, 93 clientes perderam o primeiro algarismo das duas
    coordenadas (-5.648, -48.107 virou -0.648, -8.107). O que falta sai dos
    outros clientes do municipio, e so' vale se cair perto deles."""
    vizinhos: dict[str, list[tuple[float, float]]] = {}
    for c in clientes.values():
        if c.latitude is not None and c.longitude is not None:
            vizinhos.setdefault(municipios[c.codigo], []).append((c.latitude, c.longitude))
    for codigo, (lat, lon) in cortadas.items():
        perto = vizinhos.get(municipios[codigo], [])
        if len(perto) < MINIMO_VIZINHOS:
            continue
        centro = median(p[0] for p in perto), median(p[1] for p in perto)
        candidatas = [(lat - graus, lon - 40) for graus in range(5, 14)]
        melhor = min(candidatas, key=lambda p: dist(p, centro))
        if dist(melhor, centro) <= MAXIMO_GRAUS:
            clientes[codigo].latitude, clientes[codigo].longitude = (round(v, 6) for v in melhor)


def ler_clientes(texto: str) -> dict[str, Cliente]:
    cab, linhas = _ler_csv(texto, COLUNAS_CLIENTES, "Base de clientes")
    ix = {nome: cab.index(nome) for nome in COLUNAS_CLIENTES}
    fones = [cab.index(nome) for nome in COLUNAS_TELEFONE if nome in cab]
    # O arquivo tem tres blocos de endereco com nomes de coluna repetidos;
    # o de entrega comeca em "||ENT-Tipo".
    try:
        ent = cab.index("||ENT-Tipo")
    except ValueError:
        raise PedidosError("Base de clientes: bloco do endereco de entrega nao encontrado") from None
    bloco = {nome: i for i, nome in reversed(list(enumerate(cab))) if i > ent}

    clientes: dict[str, Cliente] = {}
    cortadas: dict[str, tuple[float, float]] = {}
    municipios: dict[str, str] = {}
    for l in linhas:
        def campo(nome: str) -> str:
            i = bloco.get(nome)
            return re.sub(r"\s+", " ", l[i]).strip() if i is not None else ""

        codigo = l[ix["Regiao"]].strip().zfill(4) + l[ix["Numero"]].strip().zfill(4)
        lat, lon = _coordenada(l[ix["Coorden-X"]]), _coordenada(l[ix["Coorden-Y"]])
        valida = (
            lat is not None and lon is not None
            and LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX
        )
        municipios[codigo] = campo("Municipio").upper()
        if lat and lon and -1 < lat < 0 and -10 < lon < -5:
            cortadas[codigo] = (lat, lon)
        rua = " ".join(p for p in (l[ent].strip("| "), campo("Logradouro"), campo("Nº").lstrip("0")) if p)
        cidade = "/".join(p for p in (campo("Municipio"), campo("UF")) if p)
        cep = campo("CEP")
        partes = [rua, campo("Bairro"), cidade, f"CEP {cep}" if cep.strip("0-") else ""]
        clientes[codigo] = Cliente(
            codigo=codigo,
            nome=l[ix["Sigla"]].strip() or l[ix["Razao Social"]].strip(),
            endereco=" - ".join(p for p in partes if p),
            latitude=lat if valida else None,
            longitude=lon if valida else None,
            telefones=list(dict.fromkeys(t for i in fones if (t := normalizar_telefone(l[i])))),
        )
    _recuperar_cortadas(clientes, cortadas, municipios)
    return clientes


def _placa(texto: str) -> str:
    limpa = re.sub(r"[^A-Z0-9]", "", texto.upper())
    return f"{limpa[:3]}-{limpa[3:]}" if len(limpa) == 7 else limpa


def dias_com_pedido(texto_pedidos: str) -> set[date]:
    """Datas de pedido presentes no arquivo."""
    cab, linhas = _ler_csv(texto_pedidos, COLUNAS_PEDIDOS, "Arquivo de pedidos")
    i = cab.index("Dt.Pedido")
    dias = set()
    for texto in {l[i].strip() for l in linhas}:
        try:
            dias.add(datetime.strptime(texto, "%d/%m/%Y").date())
        except ValueError:
            continue
    return dias


def _quantidade(texto: str) -> float:
    try:
        return float(texto.strip().replace(".", "").replace(",", ".") or 0)
    except ValueError:
        raise PedidosError("Quantidade fora do formato esperado no arquivo de pedidos.") from None


def ler_acertos(texto_pedidos: str) -> dict[str, tuple[str, str]]:
    """Pedido -> (data do acerto em AAAA-MM-DD, resultado), so' dos acertados.

    O acerto e' a confirmacao do financeiro. O arquivo so' traz a data; o
    resultado sai do retorno de cada item: nenhum = Entregue, todos por
    inteiro = Devolucao, o resto = Devolucao parcial."""
    cab, linhas = _ler_csv(texto_pedidos, COLUNAS_ACERTO, "Arquivo de pedidos (acerto)")
    ix = [cab.index(nome) for nome in COLUNAS_ACERTO]
    datas: dict[str, str] = {}
    itens: dict[str, list[tuple[bool, bool]]] = {}
    for l in linhas:
        pedido, acerto, *quantidades = (l[i].strip() for i in ix)
        try:
            datas[pedido] = datetime.strptime(acerto, "%d/%m/%Y").date().isoformat()
        except ValueError:
            continue  # 00/00/0000: ainda sem acerto
        q_cx, q_un, r_cx, r_un = map(_quantidade, quantidades)
        voltou = r_cx > 0 or r_un > 0
        itens.setdefault(pedido, []).append((voltou, voltou and r_cx >= q_cx and r_un >= q_un))
    resultado = {}
    for pedido, data in datas.items():
        if not any(voltou for voltou, _ in itens[pedido]):
            texto = "Entregue"
        elif all(inteiro for _, inteiro in itens[pedido]):
            texto = "Devolução"
        else:
            texto = "Devolução parcial"
        resultado[pedido] = (data, texto)
    return resultado


def _somar_vendedor(parada: Entrega, vendedor: str, numero: str) -> None:
    vendedor = vendedor.lstrip("0")
    if vendedor.isdigit():
        pedidos = parada.vendedores.setdefault(vendedor, [])
        if numero not in pedidos:
            pedidos.append(numero)


def _somar_nota(parada: Entrega, numero: str, nota: str) -> None:
    notas = parada.notas.setdefault(numero, [])
    if nota and nota not in notas:
        notas.append(nota)


def montar_cargas(
    texto_pedidos: str,
    clientes: dict[str, Cliente],
    dia: date,
) -> dict[str, Carga]:
    """Todas as cargas de um dia (data do pedido), por romaneio, inclusive as
    de placa ignorada (ver separar_ignoradas)."""
    cab, linhas = _ler_csv(texto_pedidos, COLUNAS_PEDIDOS, "Arquivo de pedidos")
    ix = {nome: cab.index(nome) for nome in COLUNAS_PEDIDOS}
    dia_br = dia.strftime("%d/%m/%Y")

    cargas: dict[str, Carga] = {}
    paradas: dict[tuple[str, str], Entrega] = {}
    for n, l in enumerate(linhas, start=2):
        v = {nome: l[i].strip() for nome, i in ix.items()}
        placa = _placa(v["Placa"])
        if v["Dt.Pedido"] != dia_br or not v["Romaneio"].strip("0") or not placa:
            continue
        romaneio, pedido, codigo = v["Romaneio"], v["Pedido"], _codigo_cliente(v["Cliente"])
        motorista = v["Mot"].lstrip("0")
        carga = cargas.setdefault(
            romaneio, Carga(romaneio, placa, motorista, v["Ajud1"].lstrip("0")))

        nota = v["NF"].lstrip("0")
        if nota and nota not in carga.notas.setdefault(pedido, []):
            carga.notas[pedido].append(nota)
        carga.vendedores[pedido] = v["Vendedor"]
        if v["Ocorr"] == OCORRENCIA_VENDA:
            carga.com_venda.add(codigo)
        do_cliente = carga.pedidos.setdefault(codigo, [])
        if pedido not in do_cliente:
            do_cliente.append(pedido)

        # O arquivo tem uma linha por ITEM, e o cliente pode ter mais de um
        # pedido na carga: e' uma parada so', com todos os pedidos. (A baixa
        # da entrega no app tambem e' por cliente.)
        numero = pedido[-4:]
        parada = paradas.get((romaneio, codigo))
        if parada is not None:
            if numero not in parada.pedido_num.split(" / "):
                parada.pedido_num += f" / {numero}"
            _somar_vendedor(parada, v["Vendedor"], numero)
            _somar_nota(parada, numero, nota)
            continue

        cliente = clientes.get(codigo)
        entrega = Entrega(
            rota=romaneio,
            veiculo=carga.placa,
            motorista_nome=f"MOTORISTA {carga.motorista}" if carga.motorista else "",
            codigo_cliente=codigo,
            cliente=cliente.nome if cliente else f"Cliente {codigo}",
            pedido_num=numero,
            peso_kg=0.0,
            valor=0.0,
            latitude=cliente.latitude if cliente else None,
            longitude=cliente.longitude if cliente else None,
            hora_chegada="",
            hora_duracao_parada="",
            hora_entrega_original="",
            endereco=cliente.endereco if cliente else "",
            linha_origem=n,
            telefones=cliente.telefones if cliente else [],
        )
        _somar_vendedor(entrega, v["Vendedor"], numero)
        _somar_nota(entrega, numero, nota)
        paradas[(romaneio, codigo)] = entrega
        tem_ponto = cliente is not None and cliente.latitude is not None
        (carga.entregas if tem_ponto else carga.sem_coordenada).append(entrega)
    return cargas


def separar_ignoradas(cargas: dict[str, Carga]) -> tuple[dict[str, Carga], list[Carga]]:
    """Tira as cargas de PLACAS_IGNORADAS e, nas de PLACAS_SO_VENDA, os
    clientes sem venda. Devolve as que valem e, das ignoradas, as que parecem
    rota de verdade e pedem conferencia."""
    validas = {}
    for r, c in cargas.items():
        if c.placa in PLACAS_SO_VENDA:
            # Quem tem venda fica com a parada inteira, inclusive a bonificacao.
            c = replace(c, entregas=[e for e in c.entregas if e.codigo_cliente in c.com_venda],
                        sem_coordenada=[e for e in c.sem_coordenada if e.codigo_cliente in c.com_venda])
            if not c.entregas and not c.sem_coordenada:
                continue
        if c.placa not in PLACAS_IGNORADAS:
            validas[r] = c
    suspeitas = [
        c for r, c in cargas.items()
        if r not in validas
        and len(c.entregas) + len(c.sem_coordenada) >= MINIMO_PARADAS_SUSPEITA
    ]
    return validas, suspeitas


def rotas_das_cargas(cargas: dict[str, Carga]) -> dict[str, list[Entrega]]:
    """No formato que otimizar_todas espera. Carga sem nenhuma parada no mapa
    fica de fora."""
    return {r: c.entregas for r, c in cargas.items() if c.entregas}
