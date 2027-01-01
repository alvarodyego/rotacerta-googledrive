"""
Versao "nuvem" do watch_and_publish.py, ligada no Google Drive: em vez de
vigiar uma pasta local sincronizada (que exige o computador ligado),
consulta a API do Google Drive diretamente. Pensado pra rodar dentro do
GitHub Actions, agendado (cron), SEM depender de nenhum computador seu
ligado.

Variaveis de ambiente esperadas (configuradas como Secrets/Variables no
GitHub Actions -- ver README.md):
  GOOGLE_SERVICE_ACCOUNT_JSON -- conteudo do JSON da chave da conta de
      servico (Secret, nunca aparece nos logs).
  GOOGLE_DRIVE_FOLDER_ID       -- ID da pasta do Drive vigiada (Variable).
  ORIGEM_LAT, ORIGEM_LON        -- coordenada de saida do caminhao (Variables).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import date, datetime

from google_drive_client import DriveError, baixar_arquivo, listar_arquivos_pasta, servico_drive
from parsing import Entrega, parse_conteudo
from route_optimizer import otimizar_todas
from enviar_rotas import enviar
from publicar_pedidos import PASTA, levar_dias
from revendas import ARAGUAINA
from site_generator import gerar_site

PADRAO_NOME = re.compile(r"rastro_rotas.*\.txt$", re.IGNORECASE)
_DATA_NO_NOME_RE = re.compile(r"(\d{2})-(\d{2})-(\d{4})")
ARQUIVO_ESTADO = ".drive_state.json"


def log(mensagem: str) -> None:
    print(f"[{datetime.now().strftime('%d/%m/%Y %H:%M:%S')}] {mensagem}", flush=True)


def _data_do_nome(nome_arquivo: str) -> date:
    m = _DATA_NO_NOME_RE.search(nome_arquivo)
    if m:
        dia, mes, ano = (int(x) for x in m.groups())
        try:
            return date(ano, mes, dia)
        except ValueError:
            pass
    return date.today()


def _carregar_estado(caminho: str) -> dict:
    if os.path.isfile(caminho):
        with open(caminho, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def _salvar_estado(caminho: str, estado: dict) -> None:
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)


def _publicar_no_git(repo_dir: str, caminho_estado: str, mensagem: str) -> None:
    def rodar(*args: str) -> None:
        subprocess.run(["git", *args], cwd=repo_dir, check=True)

    # "docs" sempre existe (gerar_site ja' rodou antes desta chamada). Ja' o
    # arquivo de estado so' existe a partir da primeira vez que alguem foi
    # processado com sucesso -- por isso o "add" dele e' condicional (sem
    # isso, "git add" falha com "pathspec did not match any files" na
    # primeiríssima execucao do robo, antes desse arquivo nascer).
    rodar("add", "docs")
    if os.path.isfile(caminho_estado):
        rodar("add", caminho_estado)
    resultado = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=repo_dir)
    if resultado.returncode == 0:
        log("Nada mudou, pulando commit.")
        return
    rodar("commit", "-m", mensagem)
    rodar("push")
    log("Publicado no GitHub Pages.")


def _parte_do_dia(nome_arquivo: str) -> str:
    """Identifica a parte do dia pelo nome, sem a data nem o " (1)" das
    copias: "rastro_rotas2_23-12-2026 (1).txt" -> "rastro_rotas2"."""
    base = _DATA_NO_NOME_RE.sub("", os.path.splitext(nome_arquivo.lower())[0])
    return re.sub(r"\s*\(\d+\)\s*$", "", base).strip(" _-")


def partes_do_dia(itens: list[dict]) -> list[dict]:
    """O PathFind pode exportar o mesmo dia em mais de um arquivo
    (rastro_rotas_..., rastro_rotas2_...). Devolve um arquivo por parte,
    ficando com o mais recente quando a mesma parte foi enviada de novo."""
    partes: dict[str, dict] = {}
    for item in itens:
        parte = _parte_do_dia(item["name"])
        if parte not in partes or item.get("modifiedTime", "") > partes[parte].get("modifiedTime", ""):
            partes[parte] = item
    return [partes[p] for p in sorted(partes)]


def juntar_rotas(partes: list[dict[str, list[Entrega]]]) -> dict[str, list[Entrega]]:
    """Soma as rotas das partes do dia. Entrega repetida entra uma vez so';
    mesmo codigo de rota com outro veiculo/motorista vira rota separada."""
    def chave(e: Entrega) -> tuple[str, str]:
        return e.pedido_num, e.codigo_cliente

    total: dict[str, list[Entrega]] = {}
    for rotas in partes:
        for rota, entregas in rotas.items():
            dono = (entregas[0].veiculo, entregas[0].motorista_nome)
            codigo, n = rota, 1
            while codigo in total and (total[codigo][0].veiculo, total[codigo][0].motorista_nome) != dono:
                n += 1
                codigo = f"{rota}-{n}"
            existentes = total.setdefault(codigo, [])
            vistas = {chave(e) for e in existentes}
            existentes += [e for e in entregas if chave(e) not in vistas]
    return total


def _marca(item: dict) -> str:
    # md5Checksum muda toda vez que o conteudo do arquivo e' alterado --
    # usamos isso (em vez de data de modificacao) pra saber se ja
    # processamos essa versao exata do arquivo.
    return item.get("md5Checksum") or item.get("modifiedTime", "")


def processar_dia(
    data_ref: date, itens: list[dict], servico, repo_dir: str, origem_lat: float, origem_lon: float,
    estado: dict, caminho_estado: str,
) -> bool:
    """Processa todos os arquivos de um dia, juntos, e publica no git (cada
    geracao substitui o dia inteiro no site). Devolve True se publicou."""
    usados = partes_do_dia(itens)
    nomes = " + ".join(i["name"] for i in usados)
    log(f"Processando {nomes} (data de referencia: {data_ref.strftime('%d/%m/%Y')}) ...")

    partes = []
    for item in usados:
        texto = baixar_arquivo(servico, item["id"]).decode("latin-1", errors="replace")
        rotas_parte = parse_conteudo(texto)
        if not rotas_parte:
            # Melhor manter o que esta' no ar do que publicar o dia pela metade.
            log(f"  Nenhuma entrega reconhecida em {item['name']}; dia nao publicado.")
            return False
        partes.append(rotas_parte)
    rotas = juntar_rotas(partes)

    total = sum(len(v) for v in rotas.values())
    log(f"  {len(rotas)} rota(s) / {total} entrega(s).")

    resultados = otimizar_todas(rotas, origem_lat, origem_lon)
    sem_distancia_real = [r for r in resultados.values() if not r.usou_distancia_real]
    if sem_distancia_real:
        log(f"  AVISO: {len(sem_distancia_real)} rota(s) caiu(ram) para linha reta (OSRM indisponivel).")

    # Como no publicar_pedidos.py: as paginas vao para o servico, nunca para docs/.
    docs, paginas = os.path.join(repo_dir, "docs"), os.path.join(repo_dir, PASTA)
    levar_dias(docs, paginas, ARAGUAINA)
    arquivos_gerados = gerar_site(resultados, paginas, origem_lat, origem_lon, data_referencia=data_ref)
    if "index.html" not in arquivos_gerados:
        log(f"  Data {data_ref.strftime('%d/%m/%Y')} e' mais antiga que a mais recente ja processada; "
            f"so' o historico foi atualizado.")

    enviar(paginas, ARAGUAINA)
    levar_dias(paginas, docs, ARAGUAINA)

    # Salva o estado ANTES de publicar, pra esse mesmo commit ja' incluir a
    # marca desses arquivos como processados (ver nota em _publicar_no_git).
    for item in itens:
        estado[item["id"]] = _marca(item)
    _salvar_estado(caminho_estado, estado)
    _publicar_no_git(repo_dir, caminho_estado, f"Atualiza rotas de {data_ref.strftime('%d/%m/%Y')} a partir de {nomes}")
    return True


def main() -> None:
    repo_dir = os.environ.get("REPO_DIR", os.path.dirname(os.path.abspath(__file__)))
    pasta_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "")
    origem_lat = float(os.environ.get("ORIGEM_LAT", "0"))
    origem_lon = float(os.environ.get("ORIGEM_LON", "0"))

    if not pasta_id:
        sys.exit("GOOGLE_DRIVE_FOLDER_ID precisa estar configurado (ver README.md).")

    try:
        servico = servico_drive()
    except DriveError as exc:
        sys.exit(f"Erro de autenticacao: {exc}")

    log(f"Consultando pasta '{pasta_id}' no Google Drive ...")
    try:
        itens = listar_arquivos_pasta(servico, pasta_id)
    except Exception as exc:  # erro de rede/permissao da API
        sys.exit(f"Erro ao consultar o Google Drive: {exc}")

    candidatos = [i for i in itens if PADRAO_NOME.search(i.get("name", ""))]
    log(f"{len(candidatos)} arquivo(s) candidato(s) encontrados na pasta.")

    caminho_estado = os.path.join(repo_dir, ARQUIVO_ESTADO)
    estado = _carregar_estado(caminho_estado)

    algo_processado = False
    por_dia: dict[date, list[dict]] = {}
    for item in candidatos:
        por_dia.setdefault(_data_do_nome(item["name"]), []).append(item)

    for data_ref, itens_dia in sorted(por_dia.items()):
        if all(estado.get(i["id"]) == _marca(i) for i in itens_dia):
            continue
        try:
            processado = processar_dia(
                data_ref, itens_dia, servico, repo_dir, origem_lat, origem_lon,
                estado, caminho_estado,
            )
        except Exception as exc:  # nao derruba o job inteiro por um dia ruim
            log(f"  Erro ao processar {data_ref.strftime('%d/%m/%Y')}: {exc}")
            continue
        if processado:
            algo_processado = True

    if not algo_processado:
        log("Nenhum arquivo novo pra processar.")


if __name__ == "__main__":
    main()
