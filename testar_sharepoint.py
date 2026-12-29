"""Teste manual: le os Pedidos e os Clientes no SharePoint e mostra so' os
totais do ultimo dia. Nao gera nem publica nada. O log e' publico, entao nao
imprime cliente, nota nem pedido."""
from __future__ import annotations

import re
import sys
from datetime import date, datetime, timedelta, timezone

from pedidos_parser import PedidosError, ler_clientes, montar_cargas, separar_ignoradas
from sharepoint_client import SharePointError, baixar, obter_token

BASE = "00 - Base de Dados - OG"
REVENDA = "3674"  # Araguaina


def main() -> None:
    hoje = datetime.now(timezone(timedelta(hours=-3))).date()
    try:
        token = obter_token()
        print("Entrada na Microsoft: OK")
        pedidos, alterado = baixar(token, f"{BASE}/Pedidos/PEDIDOS {REVENDA} {hoje:%m%Y}.CSV")
        print(f"Pedidos: OK, salvo em {alterado}")
        clientes, alterado = baixar(token, f"{BASE}/Base Clientes/CLIENTES {REVENDA}.CSV")
        print(f"Clientes: OK, salvo em {alterado}")
        texto = pedidos.decode("latin-1")
        base = ler_clientes(clientes.decode("latin-1"))
        dias = {date(int(a), int(m), int(d))
                for d, m, a in re.findall(r"^20\d{10};.*?;(\d{2})/(\d{2})/(20\d{2});\d{4};\|\|", texto, re.M)}
        if not dias:
            sys.exit("Nenhuma data de pedido encontrada no arquivo.")
        dia = max(dias)
        validas, suspeitas = separar_ignoradas(montar_cargas(texto, base, dia))
    except (SharePointError, PedidosError) as exc:
        sys.exit(f"NAO DEU CERTO: {exc}")
    paradas = sum(len(c.entregas) for c in validas.values())
    sem = sum(len(c.sem_coordenada) for c in validas.values())
    print(f"Ultimo dia: {dia:%d/%m/%Y} | {len(validas)} cargas | {paradas} paradas | "
          f"{sem} sem coordenada | {len(suspeitas)} carga(s) ignorada(s) para conferir")


if __name__ == "__main__":
    main()
