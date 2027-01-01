"""
Gera o site estatico publicado no GitHub Pages: uma pagina HTML por rota
(link individual para cada motorista, com mapa Leaflet + lista de paradas)
e uma pagina inicial (docs/index.html) listando as rotas do dia.

Alem da pagina "de hoje" (docs/index.html e docs/rotas/*.html, que e o que
os motoristas devem usar no link fixo do dia a dia), cada execucao tambem
grava uma copia arquivada em docs/historico/<AAAA-MM-DD>/, para permitir o
filtro por data na pagina inicial. O historico nunca é apagado
automaticamente; ele so cresce um dia por vez.

O codigo e a senha (docs/acesso.js) seguram a tela, nao os arquivos: o site e o
repositorio sao publicos, com senha ligada ou nao. Por isso os arquivos
NAO devem conter nada alem do que e necessario para a entrega (sem dados financeiros da
empresa, por exemplo, alem do que ja constava no relatorio original).
"""
from __future__ import annotations

import html
import json
import os
import re
from collections import Counter
from datetime import date, datetime

from revendas import ARAGUAINA, Revenda
from route_optimizer import ResultadoRota

# Nota interna (nao exibida na pagina): o algoritmo de otimizacao usa apenas
# distancia geografica (Haversine + vizinho mais proximo) e NAO considera
# janela de horario nem prazo de entrega combinado com o cliente. Ver
# route_optimizer.py para detalhes -- essa limitacao continua valendo mesmo
# sem o aviso aparecer para o motorista.

MARCA = "Distribuidora OG de Bebidas &middot; Revendedor Autorizado Heineken"

# Config publica do Firebase (projeto "rotacertaog") -- NAO e' segredo, e'
# seguro embutir no HTML/JS publico. A seguranca de verdade vem das regras
# do Firestore (configuradas direto no console do Firebase), nao desses
# valores. Usado pra sincronizar o status de entrega (Entregue/Devolucao/
# Fechado) entre o celular do motorista e o painel do supervisor.
FIREBASE_CONFIG = {
    "apiKey": "AIzaSyDZpcc1GgdbknHdkuI4dOx1myDR6PsLPic",
    "authDomain": "rotacertaog.firebaseapp.com",
    "projectId": "rotacertaog",
    "storageBucket": "rotacertaog.firebasestorage.app",
    "messagingSenderId": "1048075742585",
    "appId": "1:1048075742585:web:424f99f9a29fa0f23593a8",
}
FIRESTORE_COLECAO_STATUS = "status_entregas"
FIRESTORE_COLECAO_AJUSTES = "ajustes_rotas"
FIRESTORE_COLECAO_FIM = "rotas_finalizadas"  # gravada por docs/app.js

_ESTILO = """
:root {
  --verde: #0a6b41; --verde-escuro: #07502f; --verde-claro: #e8f3ed;
  --texto: #17211c; --texto-2: #55625b; --fundo: #f3f5f4; --cartao: #fff; --borda: #dfe5e2;
  --entregue: #15803d; --devolucao: #c81e1e; --fechado: #a16207; --aviso: #c2410c; --pendente: #64748b;
  --raio: 12px;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; -webkit-text-size-adjust: 100%; }
body { margin: 0; font-family: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif; font-size: 16px; line-height: 1.4; color: var(--texto); background: var(--fundo); -webkit-tap-highlight-color: transparent; }
button, input, select { font: inherit; color: inherit; }
button { cursor: pointer; }
a { color: var(--verde); }
:focus-visible { outline: 3px solid #7cc4a0; outline-offset: 2px; }

/* topo */
header { display: flex; align-items: center; gap: 14px; background: #fff; border-bottom: 1px solid var(--borda); padding: 10px 16px; }
header .topo-logo { flex: none; display: block; line-height: 0; }
header .topo-logo img { width: 62px; height: auto; }
header h1 { margin: 0; font-size: 1.15rem; line-height: 1.25; font-weight: 700; }
header .sub { font-size: 0.8rem; color: var(--texto-2); margin-top: 2px; }
.voltar { display: inline-block; padding: 12px 16px; font-size: 0.9rem; font-weight: 600; text-decoration: none; }

/* filtros */
.filtro-data, .filtro-motorista { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px 16px; background: #fff; }
.filtro-motorista { padding-top: 0; }
.filtro-data label, .filtro-motorista label { font-size: 0.85rem; color: var(--texto-2); min-width: 72px; }
.filtro-data select, .filtro-motorista select { font-size: 1rem; min-height: 44px; padding: 8px 10px; border-radius: 8px; border: 1px solid #c3ccc7; background: #fff; flex: 1 1 200px; min-width: 0; max-width: 420px; }
.filtro-data select.compacta { flex: 1 1 100px; }
.filtro-data a { font-size: 0.85rem; font-weight: 600; text-decoration: none; white-space: nowrap; padding: 10px 4px; }
.atalhos { display: flex; flex-wrap: wrap; gap: 8px; padding: 12px 16px; background: #fff; border-bottom: 1px solid var(--borda); }
.atalhos a { display: flex; align-items: center; min-height: 44px; padding: 8px 14px; border: 1px solid #c3ccc7; border-radius: 8px; font-size: 0.9rem; font-weight: 600; text-decoration: none; }

@media (max-width: 560px) {
  .filtro-data label, .filtro-motorista label { flex: 1 1 100%; }
  .filtro-motorista select { max-width: none; }
}

/* mapas */
#mapa { width: 100%; height: 48vh; min-height: 320px; background: #e6ebe8; }
.mapa-geral-details { background: #fff; border-top: 1px solid var(--borda); border-bottom: 1px solid var(--borda); }
.mapa-geral-details { padding: 12px 14px; }
.mapa-geral-details summary, .gaveta > summary { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 48px; max-width: 420px; margin: 0 auto; padding: 10px 16px; border: 1px solid var(--verde); border-radius: 10px; background: var(--verde); color: #fff; font-size: 0.95rem; font-weight: 600; text-align: center; cursor: pointer; list-style: none; -webkit-user-select: none; user-select: none; }
.mapa-geral-details summary::-webkit-details-marker, .gaveta > summary::-webkit-details-marker { display: none; }
.mapa-geral-details summary:focus-visible, .gaveta > summary:focus-visible { outline: 3px solid #f2b705; outline-offset: 2px; }
.mapa-geral-details summary svg { flex: none; }
.mapa-geral-details[open] summary { margin-bottom: 12px; background: #fff; color: var(--verde); }
details > summary .ao-fechar, details[open] > summary .ao-abrir { display: none; }
details[open] > summary .ao-fechar { display: inline; }
.mapa-geral { width: 100%; height: 60vh; min-height: 400px; }
.legenda-motoristas { display: flex; flex-wrap: wrap; gap: 8px 16px; padding: 12px 16px; font-size: 0.8rem; }
.legenda-item { display: flex; align-items: center; gap: 6px; }
.legenda-cor { display: inline-block; width: 12px; height: 12px; border-radius: 50%; }
.legenda-situacao { width: 18px; height: 18px; color: #fff; font-size: 11px; line-height: 18px; font-weight: 700; text-align: center; }
.legenda-quebra { flex: 1 1 100%; color: var(--texto-2); }

/* avisos */
.aviso-linha-reta { background: #fef6dc; color: #6b4e05; font-size: 0.85rem; padding: 10px 16px; }
.aviso-ajuste { background: var(--verde-claro); color: var(--verde-escuro); font-size: 0.85rem; padding: 10px 16px; }
.rota-excluida { margin: 16px 0; padding: 14px 16px; background: #fef6dc; color: #6b4e05; border-radius: var(--raio); font-size: 0.95rem; text-align: center; }

main { max-width: 720px; margin: 0 auto; padding: 12px; }

/* rota do motorista */
ol.paradas { list-style: none; margin: 0; padding: 0; }
.parada { display: flex; gap: 12px; background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 14px; margin-bottom: 10px; }
.parada .num { background: #334155; color: #fff; border-radius: 50%; width: 32px; height: 32px; flex: none; display: flex; align-items: center; justify-content: center; font-size: 0.9rem; font-weight: 700; }
.parada .info { flex: 1; min-width: 0; }
.parada .cliente { font-weight: 700; font-size: 1rem; line-height: 1.3; overflow-wrap: anywhere; }
.parada .topo { display: flex; align-items: flex-start; gap: 10px; }
.parada .topo .cliente { flex: 1; min-width: 0; }
.vendedor { display: inline-block; padding: 1px 7px; border-radius: 6px; background: #e8f3ed; border: 1px solid #b9d8c7; color: #07502f; font-size: 0.75rem; font-weight: 700; vertical-align: 2px; white-space: nowrap; }
.telefones { flex: none; display: flex; flex-direction: column; gap: 6px; }
.telefones:empty { display: none; }
.btn-telefone { display: flex; align-items: center; justify-content: center; gap: 5px; min-height: 44px; padding: 4px 9px; border-radius: 8px; border: 1px solid var(--verde); background: var(--verde-claro); color: var(--verde-escuro); text-decoration: none; font-size: 0.78rem; line-height: 1.15; font-weight: 700; white-space: pre-line; font-variant-numeric: tabular-nums; }
.btn-telefone svg { flex: none; width: 17px; height: 17px; }
.parada .endereco { font-size: 0.9rem; margin-top: 3px; }
.parada .codigo, .parada .meta { font-size: 0.8rem; color: var(--texto-2); margin-top: 4px; }
.parada .btn-maps { display: flex; align-items: center; justify-content: center; min-height: 46px; margin-top: 12px; padding: 8px 12px; background: var(--verde); color: #fff; border-radius: 8px; text-decoration: none; font-size: 0.95rem; font-weight: 600; }
.status-botoes { display: grid; grid-template-columns: 1fr 1fr 1.25fr; gap: 8px; margin-top: 8px; }
.status-btn { min-height: 46px; padding: 6px 4px; border-radius: 8px; font-size: 0.82rem; line-height: 1.2; font-weight: 600; background: #fff; border: 1px solid currentColor; }
.status-btn.entregue { color: var(--entregue); }
.status-btn.devolucao { color: var(--devolucao); }
.status-btn.fechado { color: var(--fechado); }
.status-btn.entregue.ativo { background: var(--entregue); border-color: var(--entregue); color: #fff; }
.status-btn.devolucao.ativo { background: var(--devolucao); border-color: var(--devolucao); color: #fff; }
.status-btn.fechado.ativo { background: var(--fechado); border-color: var(--fechado); color: #fff; }
.avisar-vendedor { display: none; }
.parada.status-entregue .avisar-vendedor, .parada.status-devolucao .avisar-vendedor, .parada.status-fechado .avisar-vendedor { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }
.btn-whats { flex: 1 1 90px; display: flex; align-items: center; justify-content: center; gap: 4px; min-height: 38px; padding: 4px; border-radius: 8px; background: #0b7a55; color: #fff; text-decoration: none; font-size: clamp(0.68rem, 3.5vw, 0.8rem); font-weight: 600; white-space: nowrap; }
.btn-whats svg { flex: none; width: 14px; height: 14px; }
.parada.status-entregue .num { background: var(--entregue); }
.parada.status-devolucao .num { background: var(--devolucao); }
.parada.status-fechado .num { background: var(--fechado); }
.parada.status-entregue { background: #f4faf6; }
.parada.status-devolucao { background: #fdf5f5; }
.parada.status-fechado { background: #fdf9ee; }
.parada.tem-mensagem { border-color: var(--aviso); }
.mensagem-admin { background: var(--aviso); color: #fff; border-radius: 8px; padding: 10px 12px; font-size: 0.9rem; font-weight: 600; margin-top: 10px; }
.resumo { background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 6px 14px; font-size: 0.85rem; }
.resumo > div { display: flex; justify-content: space-between; gap: 12px; padding: 8px 0; }
.resumo > div + div { border-top: 1px solid #edf1ef; }
.resumo span { color: var(--texto-2); }
.resumo b { font-variant-numeric: tabular-nums; }

/* lista de rotas */
ul.lista-rotas { list-style: none; margin: 0; padding: 0; }
ul.lista-rotas li { margin-bottom: 10px; }
ul.lista-rotas a { display: flex; align-items: center; gap: 14px; min-height: 68px; background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 12px 16px; text-decoration: none; color: var(--texto); }
ul.lista-rotas a:hover { border-color: var(--verde); }
ul.lista-rotas a::after { content: ''; flex: none; width: 9px; height: 9px; border: solid #8a9791; border-width: 2px 2px 0 0; transform: rotate(45deg); }
ul.lista-rotas .nome { flex: 1; min-width: 0; font-size: 1.05rem; font-weight: 700; }
ul.lista-rotas .nome small { display: block; font-size: 0.85rem; font-weight: 400; color: var(--texto-2); margin-top: 2px; }
ul.lista-rotas .placa { flex: none; min-width: 92px; padding: 6px 8px; border: 1.5px solid #334155; border-radius: 6px; font-size: 0.9rem; font-weight: 700; text-align: center; white-space: nowrap; }

footer { text-align: center; font-size: 0.8rem; color: var(--texto-2); padding: 20px 16px 28px; }
footer .marca { margin-top: 8px; }

/* paineis de acompanhamento */
main#painel { max-width: 1320px; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 400px), 1fr)); gap: 12px; align-items: start; }
#painel > .rota-excluida { grid-column: 1 / -1; margin: 0; }
.painel-rota { background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 14px; min-width: 0; }
.painel-rota h2 { margin: 0 0 10px; font-size: 1.05rem; }
.painel-contagem { display: grid; grid-template-columns: repeat(4, 1fr); gap: 4px; margin-bottom: 10px; font-size: 0.75rem; color: var(--texto-2); }
.painel-contagem b { display: block; font-size: 1.4rem; line-height: 1.2; font-variant-numeric: tabular-nums; }
.painel-contagem .c-entregue b { color: var(--entregue); }
.painel-contagem .c-devolucao b { color: var(--devolucao); }
.painel-contagem .c-fechado b { color: var(--fechado); }
.painel-contagem .c-pendente b { color: var(--pendente); }
.painel-linha { display: flex; align-items: center; gap: 10px; font-size: 0.82rem; padding: 6px 0; border-top: 1px solid #edf1ef; }
.painel-linha .p-seq { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.painel-linha .p-status { font-weight: 600; white-space: nowrap; }
.painel-linha.status-entregue .p-status { color: var(--entregue); }
.painel-linha.status-devolucao .p-status { color: var(--devolucao); }
.painel-linha.status-fechado .p-status { color: var(--fechado); }
.painel-linha.status-pendente .p-status { color: var(--pendente); font-weight: 400; }
.btn-aviso { min-height: 34px; padding: 4px 10px; border-radius: 8px; border: 1px solid #c3ccc7; background: #fff; font-size: 0.78rem; white-space: nowrap; }
.fim-rota { margin: 0 0 10px; padding: 8px 12px; border-radius: 8px; background: var(--verde-claro); color: var(--verde-escuro); font-size: 0.85rem; font-weight: 600; }
.fim-rota button { min-height: 36px; margin-left: 8px; padding: 4px 12px; border-radius: 8px; border: 1px solid var(--verde); background: #fff; color: var(--verde); font-size: 0.82rem; font-weight: 600; }
.situacao-caminhoes { max-width: 1320px; margin: 12px auto 0; padding: 0 12px; }
.situacao-caminhoes > div { background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 10px 14px; font-size: 0.88rem; }
.situacao-caminhoes h2 { margin: 0 0 6px; font-size: 1rem; }
.situacao-caminhoes p { margin: 4px 0; }
.situacao-caminhoes .livre b { color: var(--entregue); }
.situacao-caminhoes .na-rua b { color: var(--aviso); }

/* cliente em mais de uma carga */
.duas-cargas { max-width: 1320px; margin: 12px auto 0; padding: 0 12px; }
main > .duas-cargas { padding: 0; margin-top: 0; }
.duas-cargas > div { background: #fdf0ef; border: 1px solid #efb9b5; border-left: 5px solid var(--devolucao); border-radius: var(--raio); padding: 10px 14px; font-size: 0.88rem; }
.duas-cargas h2 { margin: 0 0 4px; font-size: 1rem; color: #9b1c1c; }
.duas-cargas p { margin: 0; color: var(--texto-2); font-size: 0.82rem; }
.duas-cargas .dc-cliente { margin-top: 10px; padding-top: 8px; border-top: 1px solid #f3d3d0; overflow-wrap: anywhere; }
.duas-cargas ul { margin: 4px 0 0; padding-left: 18px; }
.duas-cargas li { margin: 3px 0; }
.tag-duas-cargas { background: var(--devolucao); white-space: nowrap; }
.btn-troca { min-height: 40px; margin: 0 0 10px; padding: 6px 14px; border-radius: 8px; border: 1px solid var(--verde); background: #fff; color: var(--verde); font-size: 0.85rem; font-weight: 600; }
.troca { width: min(420px, calc(100vw - 32px)); border: 0; border-radius: 14px; padding: 18px; box-shadow: 0 10px 40px rgba(0,0,0,.35); }
.troca::backdrop { background: rgba(0,0,0,.45); }
.troca h2 { margin: 0 0 6px; font-size: 1.1rem; }
.troca p { margin: 0 0 10px; font-size: 0.85rem; color: var(--texto-2); }
.troca label { display: block; margin: 8px 0 4px; font-size: 0.85rem; font-weight: 600; }
.troca input { width: 100%; box-sizing: border-box; min-height: 46px; padding: 8px 12px; border: 1px solid #c3ccc7; border-radius: 10px; font-size: 1rem; }
.troca .troca-erro { margin: 10px 0 0; color: #c81e1e; font-weight: 600; }
.troca .troca-erro:empty { display: none; }
.troca-botoes { display: grid; gap: 8px; margin-top: 14px; }
.troca-botoes button { min-height: 46px; border-radius: 10px; border: 1px solid #c3ccc7; background: #fff; font-size: 0.95rem; }
.troca-botoes .troca-salvar { border: 0; background: var(--verde); color: #fff; font-weight: 600; }
.troca-botoes button:disabled { opacity: .6; }
.btn-aviso:hover { border-color: var(--aviso); color: var(--aviso); }
.painel-atualizado { text-align: center; font-size: 0.8rem; color: var(--texto-2); padding: 8px; }

/* tela de senha */
.bloqueio { display: none; position: fixed; inset: 0; background: var(--fundo); align-items: center; justify-content: center; z-index: 9999; padding: 20px; }
body.bloqueado .bloqueio { display: flex; }
body.bloqueado > *:not(.bloqueio) { display: none !important; }
.bloqueio-caixa { max-width: 360px; width: 100%; text-align: center; background: #fff; border: 1px solid var(--borda); border-radius: 16px; padding: 28px 24px; }
.bloqueio-caixa img { width: 128px; height: auto; margin-bottom: 14px; }
.bloqueio-caixa h2 { margin: 0 0 4px; font-size: 1.2rem; }
.bloqueio-caixa p { font-size: 0.9rem; color: var(--texto-2); margin: 0 0 18px; }
.bloqueio-caixa input { width: 100%; min-height: 48px; padding: 10px 12px; border-radius: 8px; border: 1px solid #c3ccc7; margin-bottom: 10px; }
.bloqueio-caixa button { width: 100%; min-height: 48px; border-radius: 8px; border: none; background: var(--verde); color: #fff; font-weight: 600; }
.bloqueio-erro { color: var(--devolucao); font-size: 0.85rem; margin-top: 10px; min-height: 1.4em; }

/* administracao */
.secao-titulo { font-size: 1.1rem; margin: 28px 0 4px; }
main > .secao-titulo:first-child { margin-top: 8px; }
.secao-ajuda { font-size: 0.85rem; color: var(--texto-2); margin: 0 0 12px; }
.admin-msg { text-align: center; font-size: 0.85rem; }
.admin-msg:not(:empty) { padding: 8px; }
.admin-linha, .exclusao-linha, .ajuste-rota { background: var(--cartao); border: 1px solid var(--borda); border-radius: var(--raio); padding: 12px 14px; margin-bottom: 8px; }
.admin-linha { display: flex; align-items: center; gap: 10px; }
.admin-linha input { flex: 1; min-width: 0; }
.admin-linha input, .ajuste-campo select, .ajuste-campo input[type=text] { min-height: 44px; padding: 8px 10px; border-radius: 8px; border: 1px solid #c3ccc7; background: #fff; }
.admin-linha button, .admin-topo button, .exclusao-linha button, .ajuste-botoes button { min-height: 44px; padding: 8px 16px; border-radius: 8px; border: 1px solid var(--verde); background: var(--verde); color: #fff; font-size: 0.9rem; font-weight: 600; }
.exclusao-linha button.btn-excluir, .admin-topo button.btn-excluir, .ajuste-botoes button.btn-limpar { background: #fff; border-color: var(--devolucao); color: var(--devolucao); }
.gaveta { margin: 8px 0 28px; }
.gaveta > summary { margin: 0; background: #fff; border-color: #c3ccc7; color: var(--texto-2); }
.gaveta[open] > summary { margin-bottom: 14px; }
.gaveta .gaveta { margin: 16px 0 0; padding-top: 14px; border-top: 1px solid var(--borda); }
.gaveta-aviso:not(:empty) { padding: 2px 8px; border-radius: 6px; background: var(--devolucao); color: #fff; font-size: 0.72rem; white-space: nowrap; }
.admin-topo { display: flex; gap: 8px; padding: 4px 0; flex-wrap: wrap; }
.admin-topo button:disabled { opacity: 0.4; cursor: default; }
.exclusao-linha { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.exclusao-linha b { display: block; font-size: 0.95rem; }
.exclusao-linha small { color: var(--texto-2); font-size: 0.82rem; }
.exclusao-linha button { min-width: 108px; }
.exclusao-linha.excluida { background: #eef1ef; }
.exclusao-linha.excluida b { text-decoration: line-through; color: var(--texto-2); }
.exclusao-linha.excluida small { color: var(--devolucao); font-weight: 600; }
.ajuste-rota summary { font-weight: 700; font-size: 0.95rem; cursor: pointer; padding: 4px 0; }
.ajuste-rota summary small { font-weight: 400; color: var(--texto-2); }
.ajuste-campos { display: flex; gap: 10px; flex-wrap: wrap; margin: 12px 0; }
.ajuste-campo { display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; flex: 1; min-width: 160px; }
.ajuste-paradas { max-height: 360px; overflow-y: auto; border: 1px solid var(--borda); border-radius: 8px; margin-bottom: 12px; }
.ajuste-parada { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px; font-size: 0.85rem; border-bottom: 1px solid #edf1ef; }
.ajuste-parada:last-child { border-bottom: none; }
.ajuste-parada .ap-nome { flex: 1; min-width: 140px; }
.ajuste-parada .ap-pos { width: 56px; min-height: 38px; padding: 5px; border-radius: 8px; border: 1px solid #c3ccc7; text-align: center; }
.ajuste-parada .ap-mensagem { flex: 1 1 100%; min-height: 38px; padding: 6px 10px; border-radius: 8px; border: 1px solid var(--borda); }
.ajuste-parada input[type=checkbox] { width: 18px; height: 18px; vertical-align: middle; accent-color: var(--devolucao); }
.ajuste-parada.ap-excluida { opacity: 0.55; text-decoration: line-through; }
.ajuste-botoes { display: flex; gap: 8px; flex-wrap: wrap; }
.ajuste-status { font-size: 0.85rem; margin-top: 6px; min-height: 1.4em; }
.ajuste-rota.excluida { opacity: 0.6; }
.tag-ajustada, .tag-mensagem, .tag-duas-cargas, .ajuste-rota.excluida summary::after { display: inline-block; color: #fff; font-size: 0.72rem; font-weight: 600; padding: 2px 8px; border-radius: 6px; margin-left: 6px; vertical-align: middle; }
.tag-ajustada { background: var(--verde); }
.tag-mensagem { background: var(--aviso); }
.ajuste-rota.excluida summary::after { content: 'excluída'; background: var(--devolucao); }
"""

# Quem recebe o aviso do botao "Supervisor"; por enquanto, o mesmo em todas as
# rotas (definido em 29/12/2026).
SUPERVISOR = ARAGUAINA.supervisor


def _icones(raiz_rel: str, site_rel: str, instalavel: bool) -> str:
    """Icones e cor do aplicativo. `instalavel` liga o manifesto, que faz o
    aplicativo abrir sempre na lista de rotas do dia, e o app.js (instalar,
    abrir sem internet, avisar de rota nova). So' vao nas telas do motorista,
    para o atalho do painel continuar abrindo o painel."""
    linhas = [
        '<meta name="theme-color" content="#0a6b41">',
        f'<link rel="icon" type="image/png" href="{site_rel}assets/icone-192.png">',
        f'<link rel="apple-touch-icon" href="{site_rel}assets/icone-180.png">',
    ]
    if instalavel:
        linhas += [
            f'<link rel="manifest" href="{raiz_rel}manifest.webmanifest">',
            '<meta name="apple-mobile-web-app-title" content="Rota Certa">',
            f'<link rel="stylesheet" href="{site_rel}app.css">',
            f'<script src="{site_rel}app.js" defer></script>',
        ]
    return "\n".join(linhas)


def _raiz_rel(hoje_rel: str) -> str:
    """Caminho relativo ate' a pasta da revenda (docs/, em Araguaina)."""
    return hoje_rel[: hoje_rel.rfind("/") + 1]


def _site_rel(raiz_rel: str, revenda: Revenda) -> str:
    """Caminho relativo ate' docs/, onde ficam os arquivos comuns a todas."""
    return raiz_rel + ("../" if revenda.pasta else "")


def _item_lista(slug: str, rotulo: str, paradas: int | str, km: str, rota: str = "", exclusao: str = "") -> str:
    placa, _, motorista = rotulo.partition(" - ")
    return (
        f'<li data-pagina="{slug}" data-rota="{html.escape(rota)}" data-exclusao="{html.escape(exclusao)}"><a href="rotas/{slug}.html"><span class="placa">{placa}</span>'
        f'<span class="nome"><span class="quem">{motorista or placa}</span><small>{paradas} parada{"" if int(paradas) == 1 else "s"} &middot; {km} km</small></span></a></li>'
    )


_ROTA_TEMPLATE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
{icones}
<title>{rotulo} - Rota de entrega</title>
<link rel="preconnect" href="https://unpkg.com">
<link rel="preconnect" href="https://tile.openstreetmap.org" crossorigin>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>{estilo}</style>
</head>
<body>
<header>
  <a class="topo-logo" href="{raiz_rel}index.html"><img src="{site_rel}assets/logo-og.png" width="240" height="166" alt="OG Distribuidora de Bebidas"></a>
  <div>
    <h1>{rotulo}</h1>
    <div class="sub">{revenda_sub}Rota de {data_atual_br} &middot; Atualizado em {gerado_em}</div>
  </div>
</header>
<a class="voltar" href="../index.html">&lsaquo; Todas as rotas</a>
{aviso_linha_reta}<div id="avisoAjuste"></div><div id="mapa"></div>
<main>
  <ol class="paradas" id="listaParadas"></ol>
  <div class="resumo">
    <div><span>Rota (ida e volta)</span><b>{dist_otimizada:.2f} km</b></div>
    <div><span>Saída &rarr; 1ª parada</span><b>{dist_origem_primeira:.2f} km</b></div>
    <div><span>Última parada &rarr; volta</span><b>{dist_retorno:.2f} km</b></div>
  </div>
</main>
<footer><div class="marca">{marca}</div></footer>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="{site_rel}nomes-no-mapa.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
<script>
const PARADAS = {paradas_json};
const ORIGEM = {origem_json};
const TRACADO_IDA = {tracado_ida_json};
const TRACADO_VOLTA = {tracado_volta_json};
const DATA_ISO = '{data_atual_iso}';
const DIA_BANCO = '{dia_banco}';  // o dia no Firestore, por revenda (ver revendas.py)
const ROTULO_ROTA = {rotulo_json};
const NUMERO_MOTORISTA = {numero_motorista_json};
const ROTA_ID = {rota_id_json};
const PAGINA = {pagina_json};
const EXCLUSAO = {exclusao_json};
const VEICULO_ORIGINAL = {veiculo_json};
// Mudam com a troca feita no painel do controlador (aplicarTroca).
let rotuloAtual = ROTULO_ROTA, motoristaAtual = NUMERO_MOTORISTA, veiculoAtual = VEICULO_ORIGINAL;

// Status de entrega marcado pelo motorista (Entregue / Devolucao / Voltar
// depois-Fechado). Fica salvo em 2 lugares: localStorage (instantaneo,
// funciona ate' sem internet no momento do clique) e no Firestore (nuvem,
// pra sincronizar entre o celular do motorista e o painel do supervisor).
// Escopado por dia (chave inclui DATA_ISO) para que a marcacao de hoje nao
// apareca, por engano, numa rota de um dia futuro com o mesmo cliente.
const CORES_STATUS = {{ '': '#334155', entregue: '#15803d', devolucao: '#c81e1e', fechado: '#a16207' }};

let paradasEfetivas = PARADAS;

// Nomes vem do cadastro e os avisos do Firestore, onde qualquer um pode
// escrever: nunca colocar no HTML sem escapar.
function escaparHtml(texto) {{
  return String(texto).replace(/[&<>"']/g, c => ({{'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}})[c]);
}}

// Aplica um ajuste manual (feito pelo administrador) por cima da lista de
// paradas original: oculta as removidas, reordena pela posicao escolhida
// (codigo nao listado mantem a ordem relativa original, vai pro fim) e
// renumera a sequencia de 1..N -- a numeracao mostrada ao motorista e' sempre
// a "efetiva", nunca a original do PathFind quando ha ajuste.
function aplicarAjustePartadas(paradas, ajuste) {{
  let lista = paradas.slice();
  if (ajuste && ajuste.removidos && ajuste.removidos.length) {{
    const removidos = new Set(ajuste.removidos);
    lista = lista.filter(p => !removidos.has(p.codigo));
  }}
  if (ajuste && ajuste.ordem && ajuste.ordem.length) {{
    const posicao = new Map(ajuste.ordem.map((c, i) => [c, i]));
    lista.sort((a, b) => {{
      const pa = posicao.has(a.codigo) ? posicao.get(a.codigo) : Infinity;
      const pb = posicao.has(b.codigo) ? posicao.get(b.codigo) : Infinity;
      if (pa !== pb) return pa - pb;
      return a.seq - b.seq;
    }});
  }}
  const mensagens = (ajuste && ajuste.mensagens) || {{}};
  return lista.map((p, i) => Object.assign({{}}, p, {{ seq: i + 1, mensagem: mensagens[p.codigo] || null }}));
}}

let db = null;
try {{
  firebase.initializeApp({firebase_config_json});
  db = firebase.firestore();
  // Guarda no celular o que for marcado sem internet e envia quando ela
  // voltar, mesmo que o aplicativo tenha sido fechado nesse meio tempo.
  // Sem synchronizeTabs: com ele, uma aba parada em segundo plano prendia as
  // consultas das outras e a rota ficava sem a lista. Numa segunda aba a fila
  // e' so' da memoria.
  db.enablePersistence().catch(err => console.warn('Sem fila offline:', err.code));
}} catch (e) {{
  console.error('Firebase nao inicializou (marcacao vai funcionar so neste aparelho):', e);
}}

// Cliente em duas cargas do mesmo dia: "chave" e' romaneio-cliente, para uma
// entrega nao valer pela outra. O que foi marcado antes so' com o codigo do
// cliente continua valendo ate' a parada ser marcada de novo.
const CHAVES = new Map(PARADAS.filter(p => p.chave).map(p => [p.codigo, p.chave]));
const chavesDe = codigo => CHAVES.has(codigo) ? [CHAVES.get(codigo), codigo] : [codigo];
const chaveLocal = chave => 'status_' + DIA_BANCO + '_' + chave;
function lerStatus(codigo) {{
  return chavesDe(codigo).map(c => localStorage.getItem(chaveLocal(c))).find(Boolean) || '';
}}
function guardarStatus(codigo, status) {{
  if (status) localStorage.setItem(chaveLocal(chavesDe(codigo)[0]), status);
  else chavesDe(codigo).forEach(c => localStorage.removeItem(chaveLocal(c)));
}}
function salvarStatusRemoto(p, status) {{
  if (!db) return;
  const [chave] = chavesDe(p.codigo);
  const ref = c => db.collection('{firestore_colecao}').doc(DIA_BANCO + '_' + c);
  if (status) {{
    ref(chave).set({{
      data: DIA_BANCO,
      rotulo: rotuloAtual,
      codigo: chave,
      cliente: p.cliente,
      seq: p.seq,
      status: status,
      atualizado_em: firebase.firestore.FieldValue.serverTimestamp()
    }}).catch(err => console.error('Falha ao sincronizar status:', err));
  }} else {{
    chavesDe(p.codigo).forEach(c => ref(c).delete().catch(err => console.error('Falha ao limpar status remoto:', err)));
  }}
}}
function iconeNumerado(numero, cor, borda) {{
  cor = cor || '#334155';
  return L.divIcon({{
    className: 'icone-parada',
    html: '<div style="background:' + cor + ';color:#fff;border-radius:50%;width:26px;height:26px;' +
          'display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:bold;' +
          'border:2px solid ' + (borda || '#fff') + ';box-shadow:0 1px 3px rgba(0,0,0,.4);">' + numero + '</div>',
    iconSize: [26, 26],
    iconAnchor: [13, 13]
  }});
}}

function aplicarStatus(li, status, marker, numero, temMensagem) {{
  li.classList.remove('status-entregue', 'status-devolucao', 'status-fechado');
  li.querySelectorAll('.status-btn').forEach(b => b.classList.remove('ativo'));
  if (status) {{
    li.classList.add('status-' + status);
    const btn = li.querySelector('.status-btn.' + status);
    if (btn) btn.classList.add('ativo');
  }}
  if (marker) {{
    // Aviso pendente e' so' a borda: o vermelho no mapa quer dizer devolucao.
    marker.setIcon(iconeNumerado(numero, CORES_STATUS[status], !status && temMensagem ? '#f59e0b' : ''));
  }}
}}

// Aviso ao vendedor e ao supervisor (mesmo botao nas tres situacoes): abre o
// WhatsApp do motorista na conversa certa, com a mensagem pronta, e ele toca em
// enviar. Os numeros vem da lista "Contatos WhatsApp" do SharePoint. Codigo sem
// numero na lista: o WhatsApp abre pedindo para escolher o contato.
const TELEFONES_AVISO = {telefones_aviso_json};
const ICONE_WHATS = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M3 21l1.6-4.8A9 9 0 1 1 8 19.6z"/><path fill="currentColor" stroke="none" d="M9 7.2c-.9.3-1.4 1.2-1.1 2.3.7 2.9 3 5.3 6 6.1 1.1.3 2.1-.2 2.4-1.1l.1-.7-2.3-1.2-1 1.1c-1.3-.5-2.3-1.5-2.9-2.8l1-1.1-1.1-2.5z"/></svg>';
const ICONE_FEITO = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" aria-hidden="true"><path d="M4 13l5 5L20 6"/></svg>';
const TEXTOS_AVISO = {{
  entregue: ['entrega', 'ENTREGUE'],
  devolucao: ['devolução', 'DEVOLUÇÃO'],
  fechado: ['entrega não feita', 'VOLTAR DEPOIS / FECHADO']
}};
const SUPERVISOR = '{supervisor}';
function montarAvisoVendedor(li, p) {{
  const caixa = li.querySelector('.avisar-vendedor');
  const vendedores = Object.keys(p.vendedores || {{}});
  if (!vendedores.length) return;
  const avisos = vendedores.map(v => ['vendedor', v, p.vendedores[v]]);
  avisos.push(['supervisor', SUPERVISOR, Object.values(p.vendedores).flat()]);
  avisos.forEach(([cargo, codigo, pedidos]) => {{
    const notas = pedidos.flatMap(n => (p.notas || {{}})[n] || []);
    const telefone = TELEFONES_AVISO[codigo] || '';
    const a = document.createElement('a');
    const chave = 'aviso_' + DIA_BANCO + '_' + p.codigo + '_' + codigo;
    const pintar = () => {{
      const aberto = !!lerStatus(p.codigo) && localStorage.getItem(chave) === lerStatus(p.codigo);
      const nome = cargo + ' ' + codigo;
      a.innerHTML = (aberto ? ICONE_FEITO : ICONE_WHATS) + '<span></span>';
      a.lastChild.textContent = nome[0].toUpperCase() + nome.slice(1) + (telefone ? '' : ' (escolher contato)');
      a.setAttribute('aria-label', (aberto ? 'Avisar de novo o ' : 'Avisar o ') + nome + ' no WhatsApp');
    }};
    a.className = 'btn-whats';
    a.target = '_blank';
    a.rel = 'noopener';
    a.href = 'https://wa.me/';
    a.addEventListener('click', () => {{
      const situacao = lerStatus(p.codigo);
      const [assunto, titulo] = TEXTOS_AVISO[situacao];
      const texto = 'Olá! Aviso de ' + assunto +
        ' para o ' + cargo + ' ' + codigo + ':\\n' +
        '*' + titulo + '*\\n' +
        'Cliente: ' + p.cliente + ' (' + p.codigo + ')\\n' +
        (pedidos.length > 1 ? 'Pedidos: ' : 'Pedido: ') + pedidos.map(n => parseInt(n, 10)).join(' e ') + '\\n' +
        (notas.length ? (notas.length > 1 ? 'Notas fiscais: ' : 'Nota fiscal: ') + notas.join(', ') + '\\n' : '') +
        (cargo === 'supervisor' ? 'Vendedor: ' + vendedores.join(' e ') + '\\n' : '') +
        'Rota: ' + rotuloAtual + ', ' + DATA_ISO.split('-').reverse().join('/');
      a.href = 'https://wa.me/' + telefone + '?text=' + encodeURIComponent(texto);
      localStorage.setItem(chave, situacao);
      setTimeout(pintar, 500);
    }});
    li.querySelectorAll('.status-btn').forEach(b => b.addEventListener('click', () => setTimeout(pintar)));
    pintar();
    caixa.appendChild(a);
  }});
}}

// Botao de ligar. Os telefones dos clientes ficam abertos nesta pagina, que e'
// publica, por decisao da empresa em 29/12/2026.
const ICONE_FONE = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6.6 10.8c1.4 2.8 3.8 5.1 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2 1.1.4 2.3.6 3.6.6.6 0 1 .4 1 1V20c0 .6-.4 1-1 1C10.6 21 3 13.4 3 4c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.3 0 .7-.2 1z"/></svg>';
function mostrarTelefones(li, p) {{
  (p.telefones || []).forEach(numero => {{
    const [, ddd, inicio, fim] = numero.match(/^55(\\d\\d)(\\d+)(\\d{{4}})$/);
    const a = document.createElement('a');
    a.className = 'btn-telefone';
    a.href = 'tel:+' + numero;
    a.innerHTML = ICONE_FONE + '<span></span>';
    a.lastChild.textContent = '(' + ddd + ')\\n' + inicio + '-' + fim;
    a.setAttribute('aria-label', 'Ligar para ' + p.cliente + ', ' + ddd + ' ' + inicio + '-' + fim);
    li.querySelector('.telefones').appendChild(a);
  }});
}}

function iniciarPagina() {{
window.rotaAberta = true;
if (window.registrarLocalizacao) registrarLocalizacao();  // app.js
const listaEl = document.getElementById('listaParadas');
const mapa = L.map('mapa', {{ preferCanvas: true }});
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
  maxZoom: 19,
  updateWhenZooming: false,
  keepBuffer: 3,
  attribution: '&copy; OpenStreetMap contributors'
}}).addTo(mapa);

const iconeOrigem = L.divIcon({{
  className: 'icone-origem',
  html: '<div style="background:#0a6b41;color:#fff;border-radius:50%;width:26px;height:26px;' +
        'display:flex;align-items:center;justify-content:center;font-size:14px;' +
        'border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4);">&#128666;</div>',
  iconSize: [26, 26],
  iconAnchor: [13, 13]
}});

const pontos = [[ORIGEM.lat, ORIGEM.lon]];
L.marker([ORIGEM.lat, ORIGEM.lon], {{ icon: iconeOrigem }})
  .bindPopup('<b>Saída do caminhão</b>')
  .addTo(mapa);

const referencias = {{}};  // codigo -> {{ li, marker }}, usado pra aplicar o status vindo do Firestore

paradasEfetivas.forEach(p => {{
  const li = document.createElement('li');
  li.className = 'parada' + (p.mensagem ? ' tem-mensagem' : '');
  const noMapa = p.lat !== null;
  const origemTxt = (p.seq === 1) ? 'saída' : 'parada anterior';
  const metaTxt = !noMapa ? '<b>Sem localização no mapa.</b> Confirme o endereço com o cliente ou com o vendedor.'
    : 'de ' + origemTxt + ': ' + p.dist_anterior_km.toFixed(2) + ' km &middot; ' +
      (p.dist_proxima_km === null ? 'última parada' : 'próxima: ' + p.dist_proxima_km.toFixed(2) + ' km');
  const mapsUrl = noMapa ? 'https://www.google.com/maps/dir/?api=1&destination=' + p.lat + ',' + p.lon
    : 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(p.endereco);
  const mensagemHtml = p.mensagem ? '<div class="mensagem-admin">Aviso: ' + escaparHtml(p.mensagem) + '</div>' : '';
  const vendedorHtml = Object.keys(p.vendedores || {{}})
    .map(v => '<span class="vendedor">Vend. ' + v + '</span> ').join('');
  li.innerHTML =
    '<div class="num">' + p.seq + '</div>' +
    '<div class="info">' +
      '<div class="topo"><div class="cliente">' + vendedorHtml + escaparHtml(p.cliente) + '</div><div class="telefones"></div></div>' +
      '<div class="endereco">' + escaparHtml(p.endereco) + '</div>' +
      '<div class="codigo">Pedido ' + String(p.pedido).split(' / ').map(n => parseInt(n, 10)).join(' e ') + ' &middot; ' + p.codigo + '</div>' +
      '<div class="meta">' + metaTxt + '</div>' +
      mensagemHtml +
      (noMapa || p.endereco ? '<a class="btn-maps" href="' + mapsUrl + '" target="_blank" rel="noopener">' +
        (noMapa ? 'Abrir no Google Maps' : 'Procurar o endereço no Google Maps') + '</a>' : '') +
      '<div class="status-botoes">' +
        '<button type="button" class="status-btn entregue" data-status="entregue">Entregue</button>' +
        '<button type="button" class="status-btn devolucao" data-status="devolucao">Devolução</button>' +
        '<button type="button" class="status-btn fechado" data-status="fechado">Voltar depois / Fechado</button>' +
      '</div>' +
      '<div class="avisar-vendedor"></div>' +
    '</div>';
  listaEl.appendChild(li);
  montarAvisoVendedor(li, p);
  mostrarTelefones(li, p);
  if (noMapa) pontos.push([p.lat, p.lon]);
  const statusInicial = lerStatus(p.codigo);
  const marker = noMapa && L.marker([p.lat, p.lon], {{ icon: iconeNumerado(p.seq, CORES_STATUS[statusInicial]) }})
    .bindPopup('<b>' + p.seq + '. ' + p.codigo + ' - ' + escaparHtml(p.cliente) + '</b><br>' + escaparHtml(p.endereco))
    .addTo(mapa);
  aplicarStatus(li, statusInicial, marker, p.seq, !!p.mensagem);
  referencias[p.codigo] = {{ li, marker, mensagem: !!p.mensagem }};
  li.querySelectorAll('.status-btn').forEach(btn => {{
    btn.addEventListener('click', () => {{
      const status = btn.dataset.status;
      const novo = btn.classList.contains('ativo') ? '' : status;
      guardarStatus(p.codigo, novo);
      aplicarStatus(li, novo, marker, p.seq, !!p.mensagem);
      salvarStatusRemoto(p, novo);
    }});
  }});
}});

// Ao abrir a pagina, busca no Firestore o status mais recente de cada
// parada (pode ter sido marcado de outro aparelho) e sobrescreve o que
// veio do localStorage, que e' so' um cache instantaneo local.
if (db) {{
  db.collection('{firestore_colecao}').where('data', '==', DIA_BANCO).get().then(snapshot => {{
    const marcados = new Map();
    snapshot.forEach(doc => marcados.set(doc.data().codigo, doc.data().status));
    Object.entries(referencias).forEach(([codigo, ref]) => {{
      const status = chavesDe(codigo).map(c => marcados.get(c)).find(Boolean);
      if (!status || status === lerStatus(codigo)) return;
      guardarStatus(codigo, status);
      const seqNum = parseInt(ref.li.querySelector('.num').textContent, 10);
      aplicarStatus(ref.li, status, ref.marker, seqNum, ref.mensagem);
    }});
  }}).catch(err => console.error('Falha ao buscar status remoto:', err));
}}

if (pontos.length > 1) {{
  // TRACADO_IDA/TRACADO_VOLTA vem do OSRM (segue as ruas de verdade). Se o
  // servico falhou na hora de gerar a pagina, caimos para uma linha reta
  // entre os pontos, so pra sempre ter algo desenhado no mapa.
  const linhaIda = (TRACADO_IDA && TRACADO_IDA.length > 1) ? TRACADO_IDA : pontos;
  const linhaVolta = (TRACADO_VOLTA && TRACADO_VOLTA.length > 1)
    ? TRACADO_VOLTA
    : [pontos[pontos.length - 1], [ORIGEM.lat, ORIGEM.lon]];
  L.polyline(linhaIda, {{ color: '#1d4ed8', weight: 5, opacity: 0.75 }}).addTo(mapa);
  L.polyline(linhaVolta, {{ color: '#64748b', weight: 4, opacity: 0.8, dashArray: '6 8' }}).addTo(mapa);
}}
if (pontos.length) {{
  mapa.fitBounds(pontos, {{ padding: [30, 30] }});
}}
if (window.mostrarNomesNoMapa) {{
  mostrarNomesNoMapa(mapa, paradasEfetivas.filter(p => p.lat !== null).map(p => ({{ marcador: referencias[p.codigo].marker, nome: p.cliente, raio: 13 }})));
}}
// O app.js mostra neste mapa a posicao do motorista andando.
window.mapaDaRota = {{ mapa, pontos }};
dispatchEvent(new Event('mapa-pronto'));
}}  // fim de iniciarPagina()

// Antes de montar a pagina, busca se ha algum ajuste manual salvo pelo
// administrador pra essa rota+dia (troca de motorista/veiculo, ordem ou
// paradas removidas). Se houver, ele manda.
function aplicarTroca(ajuste) {{
  motoristaAtual = (ajuste && ajuste.motorista_numero) || NUMERO_MOTORISTA;
  veiculoAtual = (ajuste && ajuste.veiculo) || VEICULO_ORIGINAL;
  rotuloAtual = (veiculoAtual || 'Veiculo') + (motoristaAtual ? ' - Motorista ' + motoristaAtual : ' - Sem motorista definido');
  document.title = rotuloAtual + ' - Rota de entrega';
  const h1 = document.querySelector('header h1');
  if (h1) h1.textContent = rotuloAtual;
}}

// Mudou algo que o motorista ve (nao conta um ajuste desfeito).
function temAjuste(ajuste) {{
  return !!ajuste && !!(ajuste.motorista_numero || ajuste.veiculo || (ajuste.removidos || []).length ||
    (ajuste.ordem || []).length || Object.values(ajuste.mensagens || {{}}).some(Boolean));
}}

function iniciarComAjuste(ajuste) {{
  paradasEfetivas = aplicarAjustePartadas(PARADAS, ajuste);
  if (temAjuste(ajuste)) {{
    aplicarTroca(ajuste);
    const avisoEl = document.getElementById('avisoAjuste');
    if (avisoEl) {{
      avisoEl.className = 'aviso-ajuste';
      avisoEl.textContent = 'Esta rota foi ajustada manualmente pelo administrador.';
    }}
  }}

  iniciarPagina();
}}

function mostrarRotaExcluida() {{
  document.getElementById('mapa').style.display = 'none';
  document.querySelector('main').innerHTML =
    '<p class="rota-excluida">Esta rota foi retirada pelo administrativo. Fale com o supervisor antes de sair.</p>';
}}

// Rota excluida no painel administrativo: o registro e' por dia + romaneio
// (ver chave_exclusao). Se a consulta falhar (sem internet), a rota abre
// normalmente.
if (db) {{
  const refExclusao = db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_excluida_' + EXCLUSAO);
  // Sem internet, usa a ultima resposta guardada em vez de esperar a rede.
  const fonte = {{ source: navigator.onLine ? 'default' : 'cache' }};
  const consulta = Promise.all([
    refExclusao.get(fonte).catch(err => {{ console.error('Falha ao verificar exclusao:', err); return null; }}),
    db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + ROTA_ID).get(fonte)
      .catch(err => {{ console.error('Falha ao buscar ajuste manual:', err); return null; }})
  ]);
  // O motorista nunca pode ficar sem a lista: se o banco demorar, a rota abre
  // como foi publicada, e o que chegar depois aparece por cima.
  let aberta = false;
  let excluida = false;
  const abrir = ([exclusao, ajuste]) => {{
    const dados = ajuste && ajuste.exists ? ajuste.data() : null;
    excluida = !!(exclusao && exclusao.exists);
    if (excluida) mostrarRotaExcluida();
    else if (!aberta) iniciarComAjuste(dados);
    else if (temAjuste(dados)) {{
      aplicarTroca(dados);
      const avisoEl = document.getElementById('avisoAjuste');
      avisoEl.className = 'aviso-ajuste';
      avisoEl.innerHTML = '<b>O administrativo ajustou esta rota.</b> <a href="">Toque aqui para ver a ordem certa.</a>';
    }}
    aberta = true;
  }};
  setTimeout(() => {{ if (!aberta) abrir([null, null]); }}, 5000);
  consulta.then(respostas => {{
    abrir(respostas);
    // Se o administrativo excluir ou recolocar com a pagina aberta, recarrega.
    refExclusao.onSnapshot(doc => {{
      if (!doc.metadata.fromCache && doc.exists !== excluida) window.location.reload();
    }}, err => console.error('Falha ao acompanhar exclusao:', err));
    // Troca de motorista ou de placa com a pagina aberta: o titulo muda na hora.
    db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + ROTA_ID).onSnapshot(doc => {{
      if (excluida || doc.metadata.fromCache) return;
      const antes = rotuloAtual;
      aplicarTroca(doc.exists ? doc.data() : null);
      if (rotuloAtual === antes) return;
      const avisoEl = document.getElementById('avisoAjuste');
      avisoEl.className = 'aviso-ajuste';
      avisoEl.textContent = 'O controlador mudou esta rota para ' + rotuloAtual + '.';
    }}, err => console.error('Falha ao acompanhar a troca:', err));
  }});
}} else {{
  iniciarComAjuste(null);
}}
</script>
</body>
</html>
"""

# --- filtro de Ano/Mes/Dia, reaproveitado em index/painel/admin/analista ---
# HTML e JS ficam concatenados diretamente no texto de cada template (nao
# via .format() separado, ja que os placeholders -- manifest_rel,
# historico_base_rel, data_atual_iso/br, arquivo_destino -- so' tem valor
# real no momento em que o template inteiro e' formatado).
_HTML_FILTRO_DATA = """<div class="filtro-data">
  <label for="seletorAno">Ver rotas de:</label>
  <select id="seletorAno" class="compacta"></select>
  <select id="seletorMes" class="compacta"></select>
  <select id="seletorData"><option value="{data_atual_iso}">{data_atual_br} (hoje)</option></select>
  <a href="{hoje_rel}">Ir para hoje</a>
</div>
"""

_JS_FILTRO_DATA = """
const NOMES_MESES = ['Janeiro','Fevereiro','Março','Abril','Maio','Junho','Julho','Agosto','Setembro','Outubro','Novembro','Dezembro'];
fetch('{manifest_rel}').then(r => r.json()).then(dias => {{
  const selAno = document.getElementById('seletorAno');
  const selMes = document.getElementById('seletorMes');
  const selDia = document.getElementById('seletorData');

  dias.forEach(d => {{
    d._ano = d.data.slice(0, 4);
    d._mes = d.data.slice(5, 7);
  }});

  function popularAnos(anoSelecionado) {{
    const anos = [...new Set(dias.map(d => d._ano))].sort().reverse();
    selAno.innerHTML = '';
    anos.forEach(a => {{
      const opt = document.createElement('option');
      opt.value = a;
      opt.textContent = a;
      selAno.appendChild(opt);
    }});
    selAno.value = anos.includes(anoSelecionado) ? anoSelecionado : anos[0];
  }}

  function popularMeses(ano, mesSelecionado) {{
    const mesesDoAno = [...new Set(dias.filter(d => d._ano === ano).map(d => d._mes))].sort().reverse();
    selMes.innerHTML = '';
    mesesDoAno.forEach(m => {{
      const opt = document.createElement('option');
      opt.value = m;
      opt.textContent = NOMES_MESES[parseInt(m, 10) - 1];
      selMes.appendChild(opt);
    }});
    selMes.value = mesesDoAno.includes(mesSelecionado) ? mesSelecionado : mesesDoAno[0];
  }}

  function popularDias(ano, mes) {{
    const diasDoMes = dias.filter(d => d._ano === ano && d._mes === mes);
    selDia.innerHTML = '';
    diasDoMes.forEach(d => {{
      const opt = document.createElement('option');
      opt.value = d.data;
      opt.textContent = d.data_br + ' (' + d.rotas + ' rota(s))';
      selDia.appendChild(opt);
    }});
    if (diasDoMes.length) selDia.value = diasDoMes[0].data;
  }}

  const anoAtual = '{data_atual_iso}'.slice(0, 4);
  const mesAtual = '{data_atual_iso}'.slice(5, 7);
  popularAnos(anoAtual);
  popularMeses(selAno.value, mesAtual);
  popularDias(selAno.value, selMes.value);
  selDia.value = '{data_atual_iso}';

  function navegarParaDiaSelecionado() {{
    if (selDia.value) window.location.href = '{historico_base_rel}' + selDia.value + '/{arquivo_destino}';
  }}

  // Trocar ano/mes repopula o seletor de dia e ja' deixa o dia mais recente
  // daquele mes pre-selecionado -- sem isso, quando esse dia pre-selecionado
  // e' exatamente o que o usuario queria, o <select> de dia nunca dispara
  // 'change' (o valor nao mudou de fato) e a navegacao parece nao acontecer.
  selAno.addEventListener('change', () => {{
    popularMeses(selAno.value, selMes.value);
    popularDias(selAno.value, selMes.value);
    navegarParaDiaSelecionado();
  }});
  selMes.addEventListener('change', () => {{
    popularDias(selAno.value, selMes.value);
    navegarParaDiaSelecionado();
  }});
  selDia.addEventListener('change', navegarParaDiaSelecionado);
}}).catch(() => {{}});
"""

# --- mapa combinado (todas as entregas do dia, coloridas por motorista) --
# Reaproveitado em painel/admin/analista. Cada pagina monta sua propria
# lista de grupos ([{{ rotulo, paradas: [{{lat,lon,seq,cliente}}] }}], ja
# filtrada pelo motorista selecionado) e chama construirMapaGeral(grupos).
# So' inicializa o Leaflet quando o <details> e' aberto pela 1a vez (o mapa
# nao renderiza direito dentro de um container escondido, e nao faz sentido
# pagar o custo de centenas de marcadores se ninguem abrir).
_HTML_MAPA_GERAL = """<details class="mapa-geral-details" id="detalhesMapaGeral">
  <summary><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M9 4 3 6.5v13L9 17l6 3 6-2.5v-13L15 7 9 4zM9 4v13M15 7v13"/></svg><span class="ao-abrir">Ver mapa das entregas de hoje</span><span class="ao-fechar">Fechar o mapa</span></summary>
  <div id="mapaGeral" class="mapa-geral"></div>
  <div id="legendaMotoristas" class="legenda-motoristas"></div>
</details>
"""

_JS_MAPA_GERAL = """
// Uma cor por motorista. Sem verde, vermelho nem amarelo: no mapa eles dizem
// a situacao da parada (SITUACAO_NO_MAPA).
const PALETA_CORES = ['#1f4e78','#6a1b9a','#0891b2','#334155','#4169e1','#d946ef','#5b21b6','#78350f','#38bdf8','#0e7490','#1e1b4b','#8b7ec8','#64748b','#7dd3fc'];
const SITUACAO_NO_MAPA = {{
  entregue: ['#15803d', '&#10003;', 'Entregue'],
  devolucao: ['#c81e1e', '&#10005;', 'Devolução'],
  fechado: ['#a16207', '!', 'Voltar depois / Fechado']
}};
var mapaGeralInstancia = null;

// Ultima localizacao conhecida de cada motorista (servico de senhas, ver
// acompanharPosicoes em acesso.js), so' preenchida nas paginas que a
// pedem (hoje, os paineis do controlador e de vendas). Nas demais
// paginas que reaproveitam este bloco (admin/analista) fica vazio, e o
// mapa simplesmente nao desenha nenhum marcador de localizacao -- nao
// quebra nada.
let ultimasLocalizacoes = {{}};

function corMotorista(indice) {{
  return PALETA_CORES[indice % PALETA_CORES.length];
}}

function tempoDecorrido(timestamp) {{
  if (!timestamp || !timestamp.toDate) return '';
  const diffMin = Math.round((Date.now() - timestamp.toDate().getTime()) / 60000);
  if (diffMin < 1) return 'agora mesmo';
  if (diffMin < 60) return 'há ' + diffMin + ' min';
  return 'há ' + Math.round(diffMin / 60) + ' h';
}}

// Acima disso (em metros) a posicao veio estimada pela internet da operadora
// (GPS desligado ou fraco), e pode cair ate' em outra cidade/estado.
const LIMITE_PRECISAO_M = 1000;

// Qualquer aparelho com o link da rota grava localizacao:
// nunca colocar texto deles no HTML sem escapar.
function escaparHtml(texto) {{
  return String(texto).replace(/[&<>"']/g, c => ({{'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}})[c]);
}}

function descreverPrecisao(metros) {{
  return metros >= 1000 ? '+/- ' + (metros / 1000).toFixed(1) + ' km' : '+/- ' + Math.round(metros) + ' m';
}}

function resumirAparelho(ua) {{
  ua = String(ua || '');
  if (/iPhone|iPad/i.test(ua)) return 'iPhone';
  if (/Android/i.test(ua)) return 'Android';
  if (/Windows/i.test(ua)) return 'Computador Windows';
  if (/Macintosh/i.test(ua)) return 'Mac';
  if (/Linux/i.test(ua)) return 'Linux';
  return ua ? 'Outro aparelho' : 'Aparelho não informado';
}}

function listaAcessos(acessos) {{
  if (!Array.isArray(acessos) || !acessos.length) return '';
  const linhas = acessos.slice(-5).reverse().map(a => {{
    const quando = a && a.em ? new Date(a.em).toLocaleString('pt-BR', {{ day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }}) : '?';
    const precisao = Number(a && a.precisao_m) || 0;
    const aviso = precisao > LIMITE_PRECISAO_M ? ' &#9888; aproximada' : '';
    return escaparHtml(quando) + ' - ' + escaparHtml(descreverPrecisao(precisao)) + aviso + ' - ' + escaparHtml(resumirAparelho(a && a.aparelho));
  }});
  return '<br><br><b>Últimos acessos</b><br>' + linhas.join('<br>');
}}

// O pino toma a cor da situacao; a borda continua dizendo de qual motorista e'.
function iconeParada(cor, status) {{
  const [fundo, sinal] = SITUACAO_NO_MAPA[status] || [cor, ''];
  return L.divIcon({{
    className: 'icone-parada',
    html: '<div style="background:' + fundo + ';color:#fff;border-radius:50%;width:20px;height:20px;box-sizing:border-box;' +
          'display:flex;align-items:center;justify-content:center;font-size:11px;line-height:1;font-weight:bold;' +
          'border:2px solid ' + (sinal ? cor : '#fff') + ';box-shadow:0 0 0 1px #fff,0 1px 4px rgba(0,0,0,.5);">' + sinal + '</div>',
    iconSize: [20, 20],
    iconAnchor: [10, 10]
  }});
}}

let paradasNoMapa = [];     // {{ codigo, cor, marcador, titulo }} do mapa que esta' na tela
let situacaoNoMapa = {{}};  // codigo da marcacao -> status marcado pelo motorista
let ouvindoSituacao = false;

// Cliente em duas cargas do dia e' marcado como romaneio-cliente (ver CHAVES na
// pagina da rota).
function statusDaParada(marcados, rota, codigo) {{
  return marcados[rota + '-' + codigo] || marcados[codigo] || '';
}}

function pintarSituacao(p) {{
  const status = statusDaParada(situacaoNoMapa, p.rota, p.codigo);
  if (p.status === status) return;
  p.status = status;
  p.marcador.setIcon(iconeParada(p.cor, status));
  p.marcador.setPopupContent(p.titulo + '<br><b>' + (SITUACAO_NO_MAPA[status] || ['', '', 'Pendente'])[2] + '</b>');
}}

// So' comeca quando o mapa e' aberto. Muda a cor do pino na hora, sem refazer o
// mapa nem perder o lugar que a pessoa estava olhando.
function acompanharSituacao() {{
  if (ouvindoSituacao || !db) return;
  ouvindoSituacao = true;
  db.collection('{firestore_colecao}').where('data', '==', DIA_BANCO).onSnapshot(snapshot => {{
    situacaoNoMapa = {{}};
    snapshot.forEach(doc => {{ situacaoNoMapa[doc.data().codigo] = doc.data().status; }});
    paradasNoMapa.forEach(pintarSituacao);
  }}, err => {{ ouvindoSituacao = false; console.error('Falha ao acompanhar as marcacoes no mapa:', err); }});
}}

function construirMapaGeral(grupos) {{
  const mapa = L.map('mapaGeral', {{ preferCanvas: true }});
  L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
    maxZoom: 19,
    attribution: '&copy; OpenStreetMap contributors'
  }}).addTo(mapa);

  const iconeOrigem = L.divIcon({{
    className: 'icone-origem',
    html: '<div style="background:#0a6b41;color:#fff;border-radius:50%;width:22px;height:22px;' +
          'display:flex;align-items:center;justify-content:center;font-size:12px;' +
          'border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4);">&#128666;</div>',
    iconSize: [22, 22],
    iconAnchor: [11, 11]
  }});

  const pontos = [[ORIGEM_GERAL.lat, ORIGEM_GERAL.lon]];
  L.marker([ORIGEM_GERAL.lat, ORIGEM_GERAL.lon], {{ icon: iconeOrigem }})
    .bindPopup('<b>Saída do caminhão</b>')
    .addTo(mapa);

  const legendaEl = document.getElementById('legendaMotoristas');
  legendaEl.innerHTML = Object.values(SITUACAO_NO_MAPA).map(([cor, sinal, nome]) =>
    '<div class="legenda-item"><span class="legenda-cor legenda-situacao" style="background:' + cor + '">' + sinal + '</span>' + nome + '</div>').join('') +
    '<div class="legenda-item legenda-quebra">Pendente, na cor do motorista:</div>';
  paradasNoMapa = [];
  const nomes = [];
  grupos.forEach((grupo, i) => {{
    const cor = corMotorista(i);
    const item = document.createElement('div');
    item.className = 'legenda-item';
    item.innerHTML = '<span class="legenda-cor" style="background:' + cor + '"></span>' + escaparHtml(grupo.rotulo);
    legendaEl.appendChild(item);
    grupo.paradas.filter(p => p.lat !== null).forEach(p => {{
      pontos.push([p.lat, p.lon]);
      const parada = {{ rota: grupo.id, codigo: p.codigo, cor, titulo: '<b>' + escaparHtml(grupo.rotulo) + '</b><br>' + p.seq + '. ' + escaparHtml(p.cliente) }};
      parada.marcador = L.marker([p.lat, p.lon]).bindPopup('').addTo(mapa);
      pintarSituacao(parada);
      paradasNoMapa.push(parada);
      nomes.push({{ marcador: parada.marcador, nome: p.cliente, raio: 10 }});
    }});
  }});
  acompanharSituacao();

  const iconeLocalizacao = L.divIcon({{
    className: 'icone-localizacao-motorista',
    html: '<div style="background:#212529;color:#fff;border-radius:50%;width:24px;height:24px;' +
          'display:flex;align-items:center;justify-content:center;font-size:13px;' +
          'border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.5);">&#128666;</div>',
    iconSize: [24, 24],
    iconAnchor: [12, 12]
  }});
  const iconeAproximada = L.divIcon({{
    className: 'icone-localizacao-aproximada',
    html: '<div style="background:#9e9e9e;color:#fff;border-radius:50%;width:24px;height:24px;' +
          'display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:bold;' +
          'border:2px dashed #fff;box-shadow:0 1px 3px rgba(0,0,0,.5);">?</div>',
    iconSize: [24, 24],
    iconAnchor: [12, 12]
  }});
  Object.values(ultimasLocalizacoes).forEach(loc => {{
    if (typeof loc.lat !== 'number' || typeof loc.lon !== 'number') return;
    const aproximada = typeof loc.precisao_m === 'number' && loc.precisao_m > LIMITE_PRECISAO_M;
    // Ponto aproximado nao entra no enquadramento do mapa (senao um ponto
    // estimado em outro estado afasta o zoom de todas as entregas).
    if (!aproximada) pontos.push([loc.lat, loc.lon]);
    let popup = '<b>' + escaparHtml(loc.rotulo || 'Motorista') + '</b><br>Última localização: ' + tempoDecorrido(loc.atualizado_em);
    if (typeof loc.precisao_m === 'number') popup += '<br>Precisão: ' + escaparHtml(descreverPrecisao(loc.precisao_m));
    if (loc.aparelho) popup += '<br>Aparelho: ' + escaparHtml(resumirAparelho(loc.aparelho));
    if (aproximada) popup += '<br><span style="color:#b00020">&#9888; Localização aproximada: o GPS do celular estava desligado ou fraco e a posição foi estimada pela internet da operadora. Não é o lugar exato.</span>';
    popup += listaAcessos(loc.acessos);
    L.marker([loc.lat, loc.lon], {{ icon: aproximada ? iconeAproximada : iconeLocalizacao, zIndexOffset: aproximada ? 900 : 1000 }})
      .bindPopup(popup, {{ maxWidth: 320 }})
      .addTo(mapa);
  }});

  if (pontos.length) mapa.fitBounds(pontos, {{ padding: [30, 30] }});
  if (window.mostrarNomesNoMapa) mostrarNomesNoMapa(mapa, nomes);
  return mapa;
}}

function atualizarMapaGeral() {{
  try {{
    const detalhes = document.getElementById('detalhesMapaGeral');
    if (!detalhes || !detalhes.open) return;
    if (mapaGeralInstancia) {{
      mapaGeralInstancia.remove();
      mapaGeralInstancia = null;
    }}
    mapaGeralInstancia = construirMapaGeral(gruposParaMapa(motoristaFiltroAtual()));
    // Caminhoes ao vivo (caminhoes.js), so' no aparelho liberado.
    if (window.desenharCaminhoes) desenharCaminhoes();
  }} catch (e) {{
    console.error('Falha ao montar o mapa combinado:', e);
  }}
}}

const detalhesMapaGeralEl = document.getElementById('detalhesMapaGeral');
if (detalhesMapaGeralEl) {{
  detalhesMapaGeralEl.addEventListener('toggle', atualizarMapaGeral);
}}
"""

# --- filtro de motorista, reaproveitado em painel/admin/analista ---------
# So' cuida do <select> e de guardar o valor escolhido; quem decide o que
# esconder/mostrar com esse valor e' cada pagina, numa funcao propria
# chamada aplicarFiltroMotorista(id) (declarada com "function", nao arrow,
# pra contar com hoisting e poder vir depois deste bloco no <script>).
_HTML_FILTRO_MOTORISTA = """<div class="filtro-motorista">
  <label for="seletorMotorista">Motorista:</label>
  <select id="seletorMotorista"><option value="">Todos</option></select>
</div>
"""

_JS_FILTRO_MOTORISTA = """
var motoristaFiltroValor = '';
function motoristaFiltroAtual() {{ return motoristaFiltroValor; }}

function popularFiltroMotorista(rotas) {{
  const sel = document.getElementById('seletorMotorista');
  if (!sel) return;
  rotas.forEach(r => {{
    const opt = document.createElement('option');
    opt.value = r.id;
    opt.textContent = r.rotulo;
    sel.appendChild(opt);
  }});
  sel.addEventListener('change', () => {{
    motoristaFiltroValor = sel.value;
    aplicarFiltroMotorista(motoristaFiltroValor);
    atualizarMapaGeral();
  }});
}}
"""

_INDEX_TEMPLATE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
{icones}
<title>{titulo_pagina} - Rota Certa</title>
<style>{estilo}</style>
</head>
<body>
<header>
  <a class="topo-logo" href="{raiz_rel}index.html"><img src="{site_rel}assets/logo-og.png" width="240" height="166" alt="OG Distribuidora de Bebidas"></a>
  <div>
    <h1>{titulo_pagina}</h1>
    <div class="sub">Atualizado em {gerado_em}</div>
  </div>
</header>
""" + _HTML_FILTRO_DATA + """{aviso_lista}
<main>
  <ul class="lista-rotas">
    {itens}
  </ul>
  <p class="rota-excluida" id="semRotas" style="display:none;">Nenhuma rota disponível nesta data.</p>
</main>
<footer><div class="marca">{marca}</div></footer>

<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
<script>""" + _JS_FILTRO_DATA + """
// Esconde da lista as rotas excluidas no painel administrativo.
try {{
  firebase.initializeApp({firebase_config_json});
  firebase.firestore().collection('{firestore_colecao_ajustes}').where('data', '==', '{dia_banco}')
    .onSnapshot(snapshot => {{
      const excluidas = new Set();
      const trocas = new Map();
      snapshot.forEach(doc => {{
        const d = doc.data();
        if (d.excluida) excluidas.add(d.rota_id);
        else trocas.set(d.rota_id, d);
      }});
      let visiveis = 0;
      document.querySelectorAll('.lista-rotas li').forEach(li => {{
        // Troca de motorista ou de placa feita no painel do controlador.
        const placaEl = li.querySelector('.placa'), quemEl = li.querySelector('.quem');
        if (placaEl && quemEl) {{
          const troca = trocas.get(li.dataset.rota) || {{}};
          placaEl.dataset.original = placaEl.dataset.original || placaEl.textContent;
          quemEl.dataset.original = quemEl.dataset.original || quemEl.textContent;
          placaEl.textContent = troca.veiculo || placaEl.dataset.original;
          quemEl.textContent = troca.motorista_numero ? 'Motorista ' + troca.motorista_numero : quemEl.dataset.original;
        }}
        const fora = excluidas.has('excluida_' + li.dataset.exclusao);
        li.style.display = fora ? 'none' : '';
        if (!fora) visiveis++;
      }});
      document.getElementById('semRotas').style.display = visiveis ? 'none' : '';
    }}, err => console.error('Falha ao buscar rotas excluidas:', err));
}} catch (e) {{
  console.error('Firebase nao inicializou:', e);
}}
</script>
</body>
</html>
"""

_JS_PLACA = """function placaPadrao(texto) {{
  const limpa = texto.toUpperCase().replace(/[^A-Z0-9]/g, '');
  return /^[A-Z]{{3}}[0-9][A-Z0-9][0-9]{{2}}$/.test(limpa) ? limpa.slice(0, 3) + '-' + limpa.slice(3) : '';
}}
"""

# --- cliente em mais de uma carga no dia, no painel do controlador e no ADM ---
# Nao deveria acontecer, e a empresa quer apurar (01/01/2027). So' romaneios
# diferentes contam: dois pedidos na mesma carga sao uma entrega so'. Usa as
# rotas como estao agora, com as trocas e exclusoes feitas no painel. Nao vai
# para o supervisor de vendas nem para o motorista. As duas
# placas de PLACAS_SEM_AVISO nao contam; a OLL-3030 conta (decisao da empresa,
# 01/01/2027).
PLACAS_SEM_AVISO = ("QKA-2010", "RAS-6161")
_HTML_DUAS_CARGAS = '<section class="duas-cargas" id="duasCargas" aria-label="Clientes em mais de uma carga" aria-live="polite"></section>'
_JS_DUAS_CARGAS = """
const PLACAS_SEM_AVISO = """ + json.dumps(PLACAS_SEM_AVISO) + """;
function clientesEmDuasCargas(rotas, ajustes) {{
  const clientes = new Map();
  rotas.filter(r => !foiExcluida(r)).forEach(rota => {{
    const ajuste = ajustes[rota.id] || {{}};
    if (PLACAS_SEM_AVISO.includes(ajuste.veiculo || rota.veiculo)) return;
    rota.paradas.filter(p => !(ajuste.removidos || []).includes(p.codigo)).forEach(p => {{
      if (!clientes.has(p.codigo)) clientes.set(p.codigo, {{ codigo: p.codigo, cliente: p.cliente, cargas: [] }});
      clientes.get(p.codigo).cargas.push({{ romaneio: rota.id, placa: ajuste.veiculo || rota.veiculo,
        motorista: ajuste.motorista_numero || rota.motorista_numero, vendedores: p.vendedores || {{}}, notas: p.notas || {{}} }});
    }});
  }});
  return [...clientes.values()].filter(c => c.cargas.length > 1);
}}

function mostrarDuasCargas(rotas, ajustes) {{
  const achados = clientesEmDuasCargas(rotas, ajustes);
  const carga = c => '<li><b>Romaneio ' + escaparHtml(c.romaneio) + '</b> &middot; ' + escaparHtml(c.placa || 'sem placa') +
    ' &middot; ' + (c.motorista ? 'Motorista ' + escaparHtml(c.motorista) : 'Sem motorista definido') +
    Object.entries(c.vendedores).map(([v, pedidos]) => ' &middot; Pedido ' + escaparHtml(pedidos.join(', ')) + ' (Vend. ' + escaparHtml(v) + ')' +
      (pedidos.some(n => (c.notas[n] || []).length) ? ', NF ' + escaparHtml(pedidos.flatMap(n => c.notas[n] || []).join(', ')) : '')).join('') + '</li>';
  const html = !achados.length ? '' : '<div><h2>Apurar: ' + (achados.length === 1 ? '1 cliente' : achados.length + ' clientes') +
    ' em mais de uma carga nesta data</h2><p>O mesmo cliente não deveria sair em romaneios diferentes no mesmo dia.</p>' +
    achados.map(c => '<div class="dc-cliente"><b>' + escaparHtml(c.codigo) + ' - ' + escaparHtml(c.cliente) + '</b>: ' + c.cargas.length + ' cargas, ' +
      (new Set(c.cargas.map(x => x.placa)).size > 1 ? 'em caminhões diferentes' : 'no mesmo caminhão') +
      '<ul>' + c.cargas.map(carga).join('') + '</ul></div>').join('') + '</div>';
  // So' mexe na tela quando muda: o painel redesenha a cada marcacao.
  const el = document.getElementById('duasCargas');
  if (el.dataset.html !== html) {{ el.innerHTML = html; el.dataset.html = html; }}
  return new Map(achados.map(c => [c.codigo, c.cargas.length]));
}}
"""

_PAINEL_BASE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
{icones}
<title>{titulo_painel} - {data_atual_br}</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>{estilo}</style>
</head>
<body class="bloqueado">
<header>
  <a class="topo-logo" href="{raiz_rel}[edicao]index.html[/edicao][vendas]vendas.html[/vendas]"><img src="{site_rel}assets/logo-og.png" width="240" height="166" alt="OG Distribuidora de Bebidas"></a>
  <div>
    <h1>{titulo_painel}</h1>
    <div class="sub">Rotas de {data_atual_br}[vendas] &middot; somente acompanhamento[/vendas]</div>
  </div>
</header>
""" + _HTML_FILTRO_DATA + _HTML_FILTRO_MOTORISTA + _HTML_MAPA_GERAL + "[edicao]" + _HTML_DUAS_CARGAS + "[/edicao]" + """<section class="situacao-caminhoes" id="situacaoCaminhoes" aria-label="Situação dos caminhões"></section>
<main id="painel"></main>
[edicao]<dialog class="troca" id="dialogoTroca" aria-labelledby="trocaTitulo">
  <form id="formTroca">
    <h2 id="trocaTitulo">Trocar motorista ou placa</h2>
    <p id="trocaOriginal"></p>
    <label for="trocaMotorista">Motorista (número)</label>
    <input id="trocaMotorista" inputmode="numeric" maxlength="4" autocomplete="off" list="listaMotoristas">
    <label for="trocaPlaca">Placa</label>
    <input id="trocaPlaca" maxlength="8" autocomplete="off" autocapitalize="characters" list="listaPlacas">
    <datalist id="listaMotoristas"></datalist><datalist id="listaPlacas"></datalist>
    <p class="troca-erro" id="trocaErro" role="alert"></p>
    <div class="troca-botoes">
      <button type="submit" class="troca-salvar">Salvar troca</button>
      <button type="button" id="trocaDesfazer">Voltar ao original</button>
      <button type="button" id="trocaCancelar">Cancelar</button>
    </div>
  </form>
</dialog>
[/edicao]<div class="painel-atualizado" id="statusConexao">Conectando ao painel em tempo real...</div>
<footer><div class="marca">{marca}</div></footer>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="{site_rel}nomes-no-mapa.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
<script src="{site_rel}acesso.js"></script>
<script>
const ROTAS = {rotas_json};
const DATA_ISO = '{data_atual_iso}';
const DIA_BANCO = '{dia_banco}';  // o dia no Firestore, por revenda (ver revendas.py)
const ORIGEM_GERAL = {origem_json};
const painelEl = document.getElementById('painel');
const statusConexaoEl = document.getElementById('statusConexao');

let db = null;
try {{
  firebase.initializeApp({firebase_config_json});
  db = firebase.firestore();
}} catch (e) {{
  statusConexaoEl.textContent = 'Não foi possível conectar ao painel em tempo real.';
  console.error(e);
}}

const liberado = Acesso.exigir('[edicao]painel[/edicao][vendas]vendas[/vendas]');

const RESPOSTA_STATUS = {{ entregue: 'Entregue', devolucao: 'Devolução', fechado: 'Fechado', '': 'Pendente' }};

// Mesma logica de _ROTA_TEMPLATE: aplica um ajuste manual (feito pelo
// administrador) por cima das paradas de uma rota -- oculta removidas,
// reordena e renumera. Duplicada aqui porque este gerador estatico nao tem
// um modulo JS compartilhado entre paginas.
function aplicarAjustePartadas(paradas, ajuste) {{
  let lista = paradas.slice();
  if (ajuste && ajuste.removidos && ajuste.removidos.length) {{
    const removidos = new Set(ajuste.removidos);
    lista = lista.filter(p => !removidos.has(p.codigo));
  }}
  if (ajuste && ajuste.ordem && ajuste.ordem.length) {{
    const posicao = new Map(ajuste.ordem.map((c, i) => [c, i]));
    lista.sort((a, b) => {{
      const pa = posicao.has(a.codigo) ? posicao.get(a.codigo) : Infinity;
      const pb = posicao.has(b.codigo) ? posicao.get(b.codigo) : Infinity;
      if (pa !== pb) return pa - pb;
      return a.seq - b.seq;
    }});
  }}
  const mensagens = (ajuste && ajuste.mensagens) || {{}};
  return lista.map((p, i) => Object.assign({{}}, p, {{ seq: i + 1, mensagem: mensagens[p.codigo] || null }}));
}}

function rotuloComAjuste(rota, ajuste) {{
  if (!ajuste) return rota.rotulo;
  const numero = ajuste.motorista_numero || rota.motorista_numero;
  const placa = ajuste.veiculo || rota.veiculo;
  return numero
    ? (placa || 'Veiculo') + ' - Motorista ' + numero
    : (placa || 'Veiculo') + ' - Sem motorista definido';
}}

let ultimoStatus = {{}};
let ultimosAjustes = {{}};
let rotasExcluidas = new Set();  // rota_id dos registros de exclusao feitos na administracao
let rotasFinalizadas = {{}};  // rota -> registro do botao "Finalizar rota" (app.js)

function foiExcluida(rota) {{
  return rotasExcluidas.has('excluida_' + rota.exclusao);
}}

function horaDoFim(fim) {{
  return new Date(fim.marcada_em).toLocaleTimeString('pt-BR', {{ hour: '2-digit', minute: '2-digit' }});
}}

// O caminhao fica disponivel na hora em que TODAS as rotas dele no dia
// terminam, sem esperar a chegada (decisao da empresa, 30/12/2026). Usa a placa de agora, ja' com a troca feita no painel.
function mostrarSituacaoCaminhoes() {{
  const caminhoes = new Map();
  ROTAS.filter(r => !foiExcluida(r)).forEach(r => {{
    const placa = (ultimosAjustes[r.id] || {{}}).veiculo || r.veiculo;
    if (placa) caminhoes.set(placa, (caminhoes.get(placa) || []).concat(rotasFinalizadas[r.id] || null));
  }});
  const livres = [], naRua = [];
  [...caminhoes].sort().forEach(([placa, fins]) => {{
    if (fins.includes(null)) {{ naRua.push(placa); return; }}
    const ultimo = fins.reduce((a, b) => Date.parse(a.marcada_em) > Date.parse(b.marcada_em) ? a : b);
    livres.push(placa + ' (finalizou às ' + horaDoFim(ultimo) + ')');
  }});
  const linha = (classe, nome, itens) => '<p class="' + classe + '"><b>' + nome + ': ' + itens.length + '</b>' +
    (itens.length ? ' &middot; ' + escaparHtml(itens.join(', ')) : '') + '</p>';
  document.getElementById('situacaoCaminhoes').innerHTML = caminhoes.size
    ? '<div><h2>Caminhões desta data</h2>' + linha('livre', 'Disponíveis', livres) + linha('na-rua', 'Em rota', naRua) + '</div>' : '';
}}

[edicao]""" + _JS_DUAS_CARGAS + """[/edicao]
function renderizar() {{
  const visiveis = ROTAS.filter(r => !foiExcluida(r));
[edicao]  const emDuasCargas = mostrarDuasCargas(ROTAS, ultimosAjustes);
[/edicao]  mostrarSituacaoCaminhoes();
  painelEl.innerHTML = visiveis.length < ROTAS.length
    ? '<p class="rota-excluida">' + (ROTAS.length - visiveis.length) + ' rota(s) excluída(s) nesta data.[edicao] Para recolocar, abra o Painel ADM Geral.[/edicao]</p>'
    : '';
  visiveis.forEach(rota => {{
    const ajuste = ultimosAjustes[rota.id] || null;
    const paradasEfetivas = aplicarAjustePartadas(rota.paradas, ajuste);
    const contagem = {{ entregue: 0, devolucao: 0, fechado: 0, pendente: 0 }};
    const linhas = paradasEfetivas.map(p => {{
      const status = statusDaParada(ultimoStatus, rota.id, p.codigo);
      contagem[status || 'pendente']++;
      return '<div class="painel-linha status-' + (status || 'pendente') + '">' +
        '<span class="p-seq">' + p.seq + '. ' + escaparHtml(p.cliente) + (p.mensagem ? ' <span class="tag-mensagem">aviso</span>' : '') +
[edicao]        (emDuasCargas.has(p.codigo) ? ' <span class="tag-duas-cargas">em ' + emDuasCargas.get(p.codigo) + ' cargas</span>' : '') +
[/edicao]        '</span>' +
        '<span class="p-status">' + RESPOSTA_STATUS[status] + '</span>' +
[edicao]        '<button class="btn-aviso" data-rota="' + rota.id + '" data-codigo="' + p.codigo + '">' + (p.mensagem ? 'Editar aviso' : 'Lançar aviso') + '</button>' +
[/edicao]        '</div>';
    }}).join('');
    const card = document.createElement('div');
    card.className = 'painel-rota';
    card.dataset.rotaId = rota.id;
    card.innerHTML =
      '<h2>' + escaparHtml(rotuloComAjuste(rota, ajuste)) + (ajuste ? ' <span class="tag-ajustada">ajustada</span>' : '') + '</h2>' +
      (rotasFinalizadas[rota.id] ? '<div class="fim-rota">Rota finalizada às ' + horaDoFim(rotasFinalizadas[rota.id]) +
        (rotasFinalizadas[rota.id].automatica ? ', com todas as paradas entregues ou devolvidas' : ', pelo motorista') +
[edicao]        ' <button type="button" class="btn-reabrir" data-rota="' + escaparHtml(rota.id) + '">Reabrir</button>' +
[/edicao]        '</div>' : '') +
[edicao]      '<button type="button" class="btn-troca" data-rota="' + escaparHtml(rota.id) + '">Trocar motorista ou placa</button>' +
[/edicao]      '<div class="painel-contagem">' +
        '<span class="c-entregue"><b>' + contagem.entregue + '</b>Entregues</span>' +
        '<span class="c-devolucao"><b>' + contagem.devolucao + '</b>Devoluções</span>' +
        '<span class="c-fechado"><b>' + contagem.fechado + '</b>Fechados</span>' +
        '<span class="c-pendente"><b>' + contagem.pendente + '</b>Pendentes</span>' +
      '</div>' +
      '<div class="painel-linhas">' + linhas + '</div>';
    painelEl.appendChild(card);
  }});
  aplicarFiltroMotorista(motoristaFiltroAtual());
  // O filtro mostra o motorista e a placa depois da troca.
  document.querySelectorAll('#seletorMotorista option').forEach(opt => {{
    const rota = ROTAS.find(r => r.id === opt.value);
    if (rota) opt.textContent = rotuloComAjuste(rota, ultimosAjustes[rota.id] || null);
  }});
}}

// Esconde/mostra os cards de rota que nao batem com o motorista escolhido
// no filtro (chamada toda vez que a lista e' redesenhada, ja que
// renderizar() reconstroi o HTML do zero a cada atualizacao em tempo real).
function aplicarFiltroMotorista(id) {{
  document.querySelectorAll('.painel-rota').forEach(card => {{
    card.style.display = (!id || card.dataset.rotaId === id) ? '' : 'none';
  }});
}}

// Monta a lista de grupos (rotulo + paradas com lat/lon) pro mapa
// combinado, aplicando o mesmo ajuste manual (motorista/ordem/exclusao)
// que os cards da lista ja mostram -- e respeitando o filtro de motorista.
function gruposParaMapa(idFiltro) {{
  return ROTAS.filter(r => !foiExcluida(r) && (!idFiltro || r.id === idFiltro)).map(r => {{
    const ajuste = ultimosAjustes[r.id] || null;
    return {{ id: r.id, rotulo: rotuloComAjuste(r, ajuste), paradas: aplicarAjustePartadas(r.paradas, ajuste) }};
  }});
}}

[edicao]// Permite ao controlador lancar (ou editar) um aviso pra um pedido direto do
// painel, sem precisar entrar no admin. Escuta cliques no botao "Lancar
// aviso" via delegacao (o HTML das linhas e' recriado a cada renderizar()),
// e grava so' o campo "mensagens" desse pedido, com merge:true -- assim nao
// apaga um ajuste de motorista/veiculo/ordem que o admin/analista ja tenha
// salvo nessa mesma rota.
painelEl.addEventListener('click', ev => {{
  const btn = ev.target.closest('.btn-aviso');
  if (!btn || !db) return;
  const rotaId = btn.dataset.rota;
  const codigo = btn.dataset.codigo;
  const ajusteAtual = ultimosAjustes[rotaId];
  const mensagemAtual = (ajusteAtual && ajusteAtual.mensagens && ajusteAtual.mensagens[codigo]) || '';
  const novaMensagem = window.prompt('Aviso para o motorista sobre esse pedido:', mensagemAtual);
  if (novaMensagem === null) return;
  db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + rotaId).set({{
    data: DIA_BANCO,
    rota_id: rotaId,
    mensagens: {{ [codigo]: novaMensagem.trim() }}
  }}, {{ merge: true }}).catch(err => {{
    alert('Erro ao salvar o aviso. Confira sua internet e tente de novo.');
    console.error(err);
  }});
}});

// Reabrir uma rota finalizada: o motorista volta a poder marcar.
painelEl.addEventListener('click', ev => {{
  const btn = ev.target.closest('.btn-reabrir');
  if (!btn || !db) return;
  const rota = ROTAS.find(r => r.id === btn.dataset.rota);
  if (!confirm('Reabrir a rota ' + rotuloComAjuste(rota, ultimosAjustes[rota.id] || null) + '? O caminhão volta para "Em rota".')) return;
  liberado.then(() => db.collection('{firestore_colecao_fim}').doc(DIA_BANCO + '_' + rota.id).update({{
    reaberta_em: firebase.firestore.FieldValue.serverTimestamp()
  }})).catch(err => {{
    alert('Erro ao reabrir a rota. Confira sua internet e tente de novo.');
    console.error(err);
  }});
}});

// Troca de motorista ou de placa. Grava so' esses dois campos (merge), para
// nao apagar ordem, avisos ou paradas retiradas na administracao. O app do
// motorista le daqui na hora; o robo leva para o SharePoint (trocas_de_rota.py).
const dialogoTroca = document.getElementById('dialogoTroca');
const trocaMotoristaEl = document.getElementById('trocaMotorista');
const trocaPlacaEl = document.getElementById('trocaPlaca');
const trocaErroEl = document.getElementById('trocaErro');
let rotaEmTroca = null;

""" + _JS_PLACA + """
painelEl.addEventListener('click', ev => {{
  const btn = ev.target.closest('.btn-troca');
  if (!btn) return;
  rotaEmTroca = ROTAS.find(r => r.id === btn.dataset.rota);
  const ajuste = ultimosAjustes[rotaEmTroca.id] || {{}};
  document.getElementById('trocaOriginal').textContent = 'Nos Pedidos: ' + rotaEmTroca.rotulo + '.';
  trocaMotoristaEl.value = ajuste.motorista_numero || rotaEmTroca.motorista_numero || '';
  trocaPlacaEl.value = ajuste.veiculo || rotaEmTroca.veiculo || '';
  document.getElementById('trocaDesfazer').hidden = !(ajuste.motorista_numero || ajuste.veiculo);
  trocaErroEl.textContent = '';
  dialogoTroca.showModal();
}});

function gravarTroca(motorista, placa) {{
  if (!db) {{ trocaErroEl.textContent = 'Sem conexão. Confira sua internet e tente de novo.'; return; }}
  const botoes = dialogoTroca.querySelectorAll('button');
  botoes.forEach(b => {{ b.disabled = true; }});
  trocaErroEl.textContent = '';
  // Sem internet o banco guarda e nao responde: avisa em vez de travar a tela.
  const semResposta = new Promise((ok, falha) => setTimeout(() => falha(new Error('sem resposta')), 12000));
  Promise.race([semResposta, db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + rotaEmTroca.id).set({{
    data: DIA_BANCO,
    rota_id: rotaEmTroca.id,
    motorista_numero: motorista,
    veiculo: placa,
    atualizado_em: firebase.firestore.FieldValue.serverTimestamp()
  }}, {{ merge: true }})]).then(() => dialogoTroca.close()).catch(err => {{
    trocaErroEl.textContent = 'Não foi possível confirmar a troca. Confira sua internet e veja no painel se ela aparece antes de tentar de novo.';
    console.error(err);
  }}).finally(() => botoes.forEach(b => {{ b.disabled = false; }}));
}}

document.getElementById('formTroca').addEventListener('submit', ev => {{
  ev.preventDefault();
  const motorista = trocaMotoristaEl.value.trim().replace(/^0+/, '');
  const placa = placaPadrao(trocaPlacaEl.value);
  if (!/^[0-9]{{1,4}}$/.test(motorista)) {{ trocaErroEl.textContent = 'Digite o número do motorista, por exemplo 723.'; trocaMotoristaEl.focus(); return; }}
  if (!placa) {{ trocaErroEl.textContent = 'Confira a placa. Ela tem 3 letras e 4 caracteres, por exemplo RMB-6G37.'; trocaPlacaEl.focus(); return; }}
  // Igual ao original nao e' troca: volta a valer o que vier dos Pedidos.
  gravarTroca(motorista === rotaEmTroca.motorista_numero ? null : motorista, placa === rotaEmTroca.veiculo ? null : placa);
}});
document.getElementById('trocaDesfazer').addEventListener('click', () => gravarTroca(null, null));
document.getElementById('trocaCancelar').addEventListener('click', () => dialogoTroca.close());

function preencherOpcoes(id, valores) {{
  document.getElementById(id).append(...[...new Set(valores)].sort().map(v => new Option(v, v)));
}}
preencherOpcoes('listaPlacas', ROTAS.map(r => r.veiculo).filter(Boolean));
preencherOpcoes('listaMotoristas', ROTAS.map(r => r.motorista_numero).filter(Boolean)
  .concat(Array.from({{ length: {numero_max} - {numero_min} + 1 }}, (_, i) => String({numero_min} + i))));

[/edicao]popularFiltroMotorista(ROTAS);

// Ja renderiza a lista completa (todos "pendente") antes mesmo do Firestore
// responder, pra pagina nao ficar em branco -- e depois atualiza sozinha,
// em tempo real, toda vez que algum motorista marcar algo ou o
// administrador salvar um ajuste manual (onSnapshot nas duas colecoes).
renderizar();

if (db) {{
  db.collection('{firestore_colecao}').where('data', '==', DIA_BANCO)
    .onSnapshot(snapshot => {{
      ultimoStatus = {{}};
      snapshot.forEach(doc => {{
        const d = doc.data();
        ultimoStatus[d.codigo] = d.status;
      }});
      renderizar();
      const agora = new Date().toLocaleTimeString('pt-BR', {{ hour: '2-digit', minute: '2-digit', second: '2-digit' }});
      statusConexaoEl.textContent = 'Atualizado automaticamente às ' + agora;
    }}, err => {{
      statusConexaoEl.textContent = 'Erro ao conectar ao painel em tempo real.';
      console.error(err);
    }});

  db.collection('{firestore_colecao_fim}').where('data', '==', DIA_BANCO)
    .onSnapshot(snapshot => {{
      rotasFinalizadas = {{}};
      snapshot.forEach(doc => {{
        const d = doc.data();
        if (!d.reaberta_em && Date.parse(d.marcada_em)) rotasFinalizadas[d.rota] = d;
      }});
      renderizar();
    }}, err => console.error('Falha ao acompanhar rotas finalizadas:', err));

  db.collection('{firestore_colecao_ajustes}').where('data', '==', DIA_BANCO)
    .onSnapshot(snapshot => {{
      ultimosAjustes = {{}};
      rotasExcluidas = new Set();
      snapshot.forEach(doc => {{
        const d = doc.data();
        if (d.excluida) rotasExcluidas.add(d.rota_id);
        else if (d.motorista_numero || d.veiculo || d.ordem || d.removidos || Object.values(d.mensagens || {{}}).some(Boolean)) ultimosAjustes[d.rota_id] = d;
      }});
      renderizar();
      atualizarMapaGeral();
    }}, err => console.error('Falha ao acompanhar ajustes manuais:', err));
}}

// Ultima localizacao de cada motorista, de quando ele abre a rota no celular
// (registrarLocalizacao em app.js). So' a do dia que esta' na tela: abrir um dia
// antigo nao deve mostrar a posicao de agora como se fosse daquele dia.
liberado.then(() => Acesso.acompanharPosicoes(DIA_BANCO, posicoes => {{
  ultimasLocalizacoes = posicoes;
  atualizarMapaGeral();
}}));
""" + _JS_FILTRO_DATA + _JS_FILTRO_MOTORISTA + _JS_MAPA_GERAL + """
</script>
<script src="{site_rel}caminhoes.js"></script>
</body>
</html>
"""


def _so(template: str, fica: str, sai: str) -> str:
    """Deixa no template so' os trechos entre [fica] e [/fica]."""
    template = re.sub(rf"\[{sai}\].*?\[/{sai}\]", "", template, flags=re.S)
    return template.replace(f"[{fica}]", "").replace(f"[/{fica}]", "")


# O painel do supervisor de vendas e' o mesmo do controlador, sem nenhum botao
# nem codigo que grave: o que esta' em [edicao] nem vai para a pagina.
_PAINEL_TEMPLATE = _so(_PAINEL_BASE, fica="edicao", sai="vendas")
_VENDAS_TEMPLATE = _so(_PAINEL_BASE, fica="vendas", sai="edicao")


# Bloco de JS reaproveitado tanto em _ADMIN_TEMPLATE quanto em
# _ANALISTA_TEMPLATE (edicao de motorista/veiculo/ordem/exclusao/mensagem de
# uma rota do dia). Formatado uma unica vez (ver _JS_AJUSTE_ROTAS_RENDERED,
# mais abaixo) e embutido como texto pronto nos dois templates, ja que este
# gerador estatico nao tem um modulo JS compartilhado de verdade.
_JS_AJUSTE_ROTAS = """
// --- ajuste manual de rotas (motorista, veiculo, ordem, exclusao, mensagem) ---
// So' vai para o banco o que a pessoa mudou nesta tela: a troca feita pelo
// controlador enquanto ela estava aberta nao pode ser apagada.
const ajusteCarregado = {{}};  // id da rota -> o que o formulario mostrava

""" + _JS_PLACA + """

function montarCardAjuste(rota) {{
  const card = document.createElement('details');
  card.className = 'ajuste-rota';
  card.dataset.rotaId = rota.id;
  card.innerHTML =
    '<summary>' + rota.rotulo + ' <small>(' + rota.paradas.length + ' paradas)</small></summary>' +
    '<div class="ajuste-campos">' +
      '<div class="ajuste-campo">' +
        '<label for="ajusteMotorista-' + rota.id + '">Motorista</label>' +
        '<select id="ajusteMotorista-' + rota.id + '"></select>' +
      '</div>' +
      '<div class="ajuste-campo">' +
        '<label for="ajusteVeiculo-' + rota.id + '">Veículo (placa)</label>' +
        '<input type="text" id="ajusteVeiculo-' + rota.id + '" placeholder="' + (rota.veiculo || 'sem veículo') + '">' +
      '</div>' +
    '</div>' +
    '<div class="ajuste-paradas" id="ajusteParadas-' + rota.id + '"></div>' +
    '<div class="ajuste-botoes">' +
      '<button class="btn-salvar">Salvar ajustes</button>' +
      '<button class="btn-limpar">Limpar ajustes (voltar ao original)</button>' +
    '</div>' +
    '<div class="ajuste-status" id="ajusteStatus-' + rota.id + '"></div>';

  const selMotorista = card.querySelector('#ajusteMotorista-' + rota.id);
  const optManter = document.createElement('option');
  optManter.value = '';
  optManter.textContent = 'Manter original (' + (rota.motorista_numero || 'sem motorista') + ')';
  selMotorista.appendChild(optManter);
  for (let n = NUMERO_MIN; n <= NUMERO_MAX; n++) {{
    const opt = document.createElement('option');
    opt.value = String(n);
    opt.textContent = String(n);
    selMotorista.appendChild(opt);
  }}

  const paradasEl = card.querySelector('#ajusteParadas-' + rota.id);
  rota.paradas.forEach(p => {{
    const linha = document.createElement('div');
    linha.className = 'ajuste-parada';
    linha.dataset.codigo = p.codigo;
    linha.innerHTML =
      '<input type="number" class="ap-pos" value="' + p.seq + '">' +
      '<span class="ap-nome">' + p.seq + '. ' + escaparHtml(p.cliente) + ' <small>(' + p.codigo + ')</small></span>' +
      '<label><input type="checkbox" class="ap-excluir"> excluir</label>' +
      '<input type="text" class="ap-mensagem" placeholder="Mensagem pro motorista sobre esse pedido (opcional)">';
    linha.querySelector('.ap-excluir').addEventListener('change', ev => {{
      linha.classList.toggle('ap-excluida', ev.target.checked);
    }});
    paradasEl.appendChild(linha);
  }});

  card.querySelector('.btn-salvar').addEventListener('click', () => salvarAjuste(rota));
  card.querySelector('.btn-limpar').addEventListener('click', () => limparAjuste(rota));

  return card;
}}

function lerFormulario(rota) {{
  const motoristaEl = document.getElementById('ajusteMotorista-' + rota.id);
  const veiculoEl = document.getElementById('ajusteVeiculo-' + rota.id);
  const linhas = Array.from(document.querySelectorAll('#ajusteParadas-' + rota.id + ' .ajuste-parada'));

  const removidos = [];
  const comPosicao = [];
  const mensagens = {{}};
  linhas.forEach((linha, i) => {{
    const codigo = linha.dataset.codigo;
    const mensagem = linha.querySelector('.ap-mensagem').value.trim();
    if (mensagem) mensagens[codigo] = mensagem;
    if (linha.querySelector('.ap-excluir').checked) {{ removidos.push(codigo); return; }}
    const pos = parseFloat(linha.querySelector('.ap-pos').value);
    comPosicao.push({{ codigo: codigo, pos: isNaN(pos) ? i : pos, i: i }});
  }});
  comPosicao.sort((a, b) => (a.pos - b.pos) || (a.i - b.i));
  const ordem = comPosicao.map(x => x.codigo);

  return {{ motorista_numero: motoristaEl.value || null, veiculo: veiculoEl.value.trim() || null, removidos, ordem, mensagens }};
}}

function salvarAjuste(rota) {{
  const statusEl = document.getElementById('ajusteStatus-' + rota.id);
  const avisar = (texto, cor) => {{ statusEl.textContent = texto; statusEl.style.color = cor || ''; }};
  const antes = ajusteCarregado[rota.id], agora = lerFormulario(rota);
  if (!antes) {{ avisar('Os ajustes desta rota ainda não carregaram. Confira sua internet e abra a tela de novo.', '#c81e1e'); return; }}
  if (agora.veiculo && agora.veiculo !== antes.veiculo) {{
    agora.veiculo = placaPadrao(agora.veiculo);
    if (!agora.veiculo) {{ avisar('Nada foi salvo. Confira a placa: ela tem 3 letras e 4 caracteres, por exemplo RMB-6G37.', '#c81e1e'); return; }}
    // Igual ao original nao e' troca: volta a valer o que vier dos Pedidos.
    if (agora.veiculo === rota.veiculo) agora.veiculo = null;
  }}
  if (agora.motorista_numero === rota.motorista_numero) agora.motorista_numero = null;
  const mudou = {{}};
  ['motorista_numero', 'veiculo', 'removidos', 'ordem'].forEach(c => {{
    if (JSON.stringify(agora[c]) !== JSON.stringify(antes[c])) mudou[c] = agora[c];
  }});
  // O aviso apagado vira texto vazio: gravando junto (merge), faltar nao apaga.
  const avisos = {{}};
  new Set([...Object.keys(antes.mensagens), ...Object.keys(agora.mensagens)]).forEach(c => {{
    if ((agora.mensagens[c] || '') !== (antes.mensagens[c] || '')) avisos[c] = agora.mensagens[c] || '';
  }});
  if (Object.keys(avisos).length) mudou.mensagens = avisos;
  if (!Object.keys(mudou).length) {{ avisar('Nada mudou nesta rota.'); return; }}
  avisar('Salvando...');
  db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + rota.id).set({{
    data: DIA_BANCO,
    rota_id: rota.id,
    ...mudou,
    atualizado_em: firebase.firestore.FieldValue.serverTimestamp()
  }}, {{ merge: true }})
    .then(() => {{
      ajusteCarregado[rota.id] = agora;
      document.getElementById('ajusteVeiculo-' + rota.id).value = agora.veiculo || '';
      document.getElementById('ajusteMotorista-' + rota.id).value = agora.motorista_numero || '';
      avisar('Ajustes salvos.', '#15803d');
    }})
    .catch(err => {{ statusEl.textContent = 'Erro ao salvar os ajustes.'; statusEl.style.color = '#c81e1e'; console.error(err); }});
}}

function limparAjuste(rota) {{
  const statusEl = document.getElementById('ajusteStatus-' + rota.id);
  db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + rota.id).delete()
    .then(() => {{
      statusEl.textContent = 'Ajustes removidos, rota voltou ao original.';
      statusEl.style.color = '#15803d';
      document.getElementById('ajusteMotorista-' + rota.id).value = '';
      document.getElementById('ajusteVeiculo-' + rota.id).value = '';
      document.querySelectorAll('#ajusteParadas-' + rota.id + ' .ajuste-parada').forEach((linha, i) => {{
        linha.querySelector('.ap-excluir').checked = false;
        linha.classList.remove('ap-excluida');
        linha.querySelector('.ap-pos').value = i + 1;
        linha.querySelector('.ap-mensagem').value = '';
      }});
      ajusteCarregado[rota.id] = lerFormulario(rota);
    }})
    .catch(err => {{ statusEl.textContent = 'Erro ao limpar os ajustes.'; statusEl.style.color = '#c81e1e'; console.error(err); }});
}}

// --- exclusao de rotas ---------------------------------------------------
// Um documento por rota excluida, na mesma colecao dos ajustes, com o romaneio
// na chave (ver chave_exclusao): assim a exclusao segue a carga certa mesmo que
// um arquivo novo mude a placa ou o motorista. So' volta em Recolocar.
let rotasExcluidas = new Set();
let ajustesSalvos = {{}};  // id da rota -> ajuste que esta' no banco agora

function foiExcluida(rota) {{
  return rotasExcluidas.has('excluida_' + rota.exclusao);
}}

function refExclusao(rota) {{
  return db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_excluida_' + rota.exclusao);
}}

function acompanharExclusoes(aoMudar) {{
  if (!db) return;
  db.collection('{firestore_colecao_ajustes}').where('data', '==', DIA_BANCO).onSnapshot(snapshot => {{
    rotasExcluidas = new Set();
    ajustesSalvos = {{}};
    snapshot.forEach(doc => {{
      const d = doc.data();
      if (d.excluida) rotasExcluidas.add(d.rota_id); else ajustesSalvos[d.rota_id] = d;
    }});
    ROTAS_HOJE.forEach(rota => {{
      const card = document.querySelector('.ajuste-rota[data-rota-id="' + rota.id + '"]');
      if (card) card.classList.toggle('excluida', foiExcluida(rota));
    }});
    atualizarMapaGeral();
    if (aoMudar) aoMudar();
  }}, err => console.error('Falha ao acompanhar exclusoes:', err));
}}

function carregarAjustes() {{
  const listaEl = document.getElementById('listaAjustes');
  listaEl.innerHTML = '';
  if (!ROTAS_HOJE.length) {{
    listaEl.innerHTML = '<p class="secao-ajuda">Nenhuma rota gerada ainda hoje.</p>';
    return;
  }}
  ROTAS_HOJE.forEach(rota => {{
    const card = montarCardAjuste(rota);
    listaEl.appendChild(card);
    db.collection('{firestore_colecao_ajustes}').doc(DIA_BANCO + '_' + rota.id).get().then(doc => {{
      ajusteCarregado[rota.id] = lerFormulario(rota);
      if (!doc.exists) return;
      const d = doc.data();
      if (d.motorista_numero) {{
        // O painel aceita numeros fora da lista (799, por exemplo).
        const sel = document.getElementById('ajusteMotorista-' + rota.id);
        if (![...sel.options].some(o => o.value === d.motorista_numero)) sel.add(new Option(d.motorista_numero, d.motorista_numero));
        sel.value = d.motorista_numero;
      }}
      if (d.veiculo) document.getElementById('ajusteVeiculo-' + rota.id).value = d.veiculo;
      const removidos = new Set(d.removidos || []);
      const posicao = new Map((d.ordem || []).map((c, i) => [c, i]));
      const mensagens = d.mensagens || {{}};
      document.querySelectorAll('#ajusteParadas-' + rota.id + ' .ajuste-parada').forEach(linha => {{
        const codigo = linha.dataset.codigo;
        if (removidos.has(codigo)) {{
          linha.querySelector('.ap-excluir').checked = true;
          linha.classList.add('ap-excluida');
        }}
        if (posicao.has(codigo)) {{
          linha.querySelector('.ap-pos').value = posicao.get(codigo) + 1;
        }}
        if (mensagens[codigo]) {{
          linha.querySelector('.ap-mensagem').value = mensagens[codigo];
        }}
      }});
      ajusteCarregado[rota.id] = lerFormulario(rota);
      card.querySelector('summary').insertAdjacentHTML('beforeend', ' <span class="tag-ajustada">ajustada</span>');
    }}).catch(err => console.error('Falha ao carregar ajuste existente:', err));
  }});
}}
"""
_JS_AJUSTE_ROTAS_RENDERED = _JS_AJUSTE_ROTAS.format(firestore_colecao_ajustes=FIRESTORE_COLECAO_AJUSTES)


_ADMIN_TEMPLATE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
{icones}
<title>Painel ADM Geral</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>{estilo}</style>
</head>
<body class="bloqueado">
<header>
  <a class="topo-logo" href="{raiz_rel}index.html"><img src="{site_rel}assets/logo-og.png" width="240" height="166" alt="OG Distribuidora de Bebidas"></a>
  <div>
    <h1>Painel ADM Geral</h1>
    <div class="sub">Rotas de {data_atual_br}</div>
  </div>
</header>
""" + _HTML_FILTRO_DATA + _HTML_FILTRO_MOTORISTA + _HTML_MAPA_GERAL + "<main>\n  " + _HTML_DUAS_CARGAS + """
  <div class="admin-msg" id="exclusaoMsg" role="status"></div>
  <details class="gaveta" id="gavetaExclusao">
    <summary><span class="ao-abrir">Excluir ou recolocar rotas</span><span class="ao-fechar">Fechar</span><span class="gaveta-aviso" id="totalExcluidas"></span></summary>
    <p class="secao-ajuda">
      A rota excluída some da lista e do link do motorista na hora, e não volta
      sozinha quando um arquivo novo do mesmo dia é lido. Para devolver, clique
      em Recolocar: ela volta com os dados do último arquivo.
    </p>
    <div id="listaExclusao"></div>
    <details class="gaveta">
      <summary><span class="ao-abrir">Todas de uma vez</span><span class="ao-fechar">Fechar</span></summary>
      <div class="admin-topo">
        <button id="btnExcluirTodas" class="btn-excluir">Excluir todas</button>
        <button id="btnRecolocarTodas">Recolocar todas</button>
      </div>
    </details>
  </details>

  <h2 class="secao-titulo">Ajustar rotas de hoje</h2>
  <div id="listaAjustes"></div>
</main>
<footer><div class="marca">{marca}</div></footer>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="{site_rel}nomes-no-mapa.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
<script src="{site_rel}acesso.js"></script>
<script>
const NUMERO_MIN = {numero_min};
const NUMERO_MAX = {numero_max};
const DATA_ISO = '{data_atual_iso}';
const DIA_BANCO = '{dia_banco}';  // o dia no Firestore, por revenda (ver revendas.py)
const ROTAS_HOJE = {rotas_hoje_json};
const ORIGEM_GERAL = {origem_json};

let db = null;
try {{
  firebase.initializeApp({firebase_config_json});
  db = firebase.firestore();
}} catch (e) {{
  console.error(e);
}}

// Filtro de motorista: esconde os cards de "Ajustar rotas de hoje" que nao
// batem, e filtra o que aparece no mapa combinado (que aqui usa sempre as
// paradas originais do PathFind, sem juntar ajuste manual -- o objetivo do
// mapa aqui e' so' ajudar a enxergar onde fica tudo enquanto edita).
function aplicarFiltroMotorista(id) {{
  document.querySelectorAll('.ajuste-rota').forEach(card => {{
    card.style.display = (!id || card.dataset.rotaId === id) ? '' : 'none';
  }});
}}
function gruposParaMapa(idFiltro) {{
  return ROTAS_HOJE.filter(r => !foiExcluida(r) && (!idFiltro || r.id === idFiltro)).map(r => ({{ id: r.id, rotulo: nomeDaRota(r), paradas: r.paradas }}));
}}
popularFiltroMotorista(ROTAS_HOJE);

{js_ajuste_rotas}

const exclusaoMsgEl = document.getElementById('exclusaoMsg');

// A exclusao fica atras de um botao, para ninguem excluir rota sem querer
// (pedido da empresa, 01/01/2027). Ao sair da tela, fecha de novo: o celular
// pode devolver a pagina como ela estava.
window.addEventListener('pagehide', () => document.querySelectorAll('.gaveta').forEach(g => {{ g.open = false; }}));
document.getElementById('gavetaExclusao').addEventListener('toggle', ev => {{
  if (ev.target.open) montarListaExclusao();
  else ev.target.querySelectorAll('.gaveta').forEach(g => {{ g.open = false; }});
}});

// Placa e motorista de agora, ja' com a troca feita no painel.
function nomeDaRota(rota) {{
  const ajuste = ajusteCarregado[rota.id] || {{}};
  const motorista = ajuste.motorista_numero || rota.motorista_numero;
  return (ajuste.veiculo || rota.veiculo || 'Veículo') + ' - ' + (motorista ? 'Motorista ' + motorista : 'Sem motorista definido');
}}

function montarListaExclusao() {{
  const listaEl = document.getElementById('listaExclusao');
  listaEl.innerHTML = '';
  ROTAS_HOJE.forEach(rota => {{
    const fora = foiExcluida(rota);
    const linha = document.createElement('div');
    linha.className = 'exclusao-linha' + (fora ? ' excluida' : '');
    linha.innerHTML = '<span><b></b><small></small></span><button></button>';
    linha.querySelector('b').textContent = nomeDaRota(rota);
    linha.querySelector('small').textContent = 'Romaneio ' + rota.id + ' · ' + (fora ? 'Excluída' : rota.paradas.length + (rota.paradas.length === 1 ? ' parada' : ' paradas'));
    const btn = linha.querySelector('button');
    btn.textContent = fora ? 'Recolocar' : 'Excluir';
    if (!fora) btn.className = 'btn-excluir';
    btn.addEventListener('click', () => mudarExclusao([rota], !fora));
    listaEl.appendChild(linha);
  }});
  const fora = ROTAS_HOJE.filter(foiExcluida).length;
  document.getElementById('totalExcluidas').textContent = fora ? fora + (fora === 1 ? ' excluída' : ' excluídas') : '';
  document.getElementById('btnExcluirTodas').disabled = ROTAS_HOJE.every(foiExcluida);
  document.getElementById('btnRecolocarTodas').disabled = !ROTAS_HOJE.some(foiExcluida);
}}

function mudarExclusao(rotas, excluir) {{
  const nome = rotas.length === 1 ? 'a rota ' + nomeDaRota(rotas[0]) + ' (romaneio ' + rotas[0].id + ')' : 'TODAS as ' + rotas.length + ' rotas de {data_atual_br}';
  if (excluir && !confirm('Excluir ' + nome + '?\\n\\nO motorista deixa de ver na hora. Você pode recolocar depois.')) return;
  const lote = db.batch();
  rotas.forEach(rota => {{
    if (excluir) {{
      lote.set(refExclusao(rota), {{
        data: DIA_BANCO,
        rota_id: 'excluida_' + rota.exclusao,  // nunca igual ao rota_id de um ajuste
        pagina: rota.pagina,
        rotulo: rota.rotulo,
        excluida: true,
        atualizado_em: firebase.firestore.FieldValue.serverTimestamp()
      }});
    }} else {{
      lote.delete(refExclusao(rota));
    }}
  }});
  exclusaoMsgEl.style.color = '';
  exclusaoMsgEl.textContent = 'Salvando...';
  lote.commit().then(() => {{
    exclusaoMsgEl.style.color = '#15803d';
    exclusaoMsgEl.textContent = excluir ? 'Excluída(s): ' + nome + '.' : 'Recolocada(s): ' + nome + '.';
  }}).catch(err => {{
    exclusaoMsgEl.style.color = '#c81e1e';
    exclusaoMsgEl.textContent = 'Erro ao salvar. Confira sua internet e tente de novo.';
    console.error(err);
  }});
}}

document.getElementById('btnExcluirTodas').addEventListener('click', () => mudarExclusao(ROTAS_HOJE, true));
document.getElementById('btnRecolocarTodas').addEventListener('click', () => mudarExclusao(ROTAS_HOJE, false));

""" + _JS_DUAS_CARGAS + """
function abrirAdministracao() {{
  const atualizar = () => {{ montarListaExclusao(); mostrarDuasCargas(ROTAS_HOJE, ajustesSalvos); }};
  atualizar();
  carregarAjustes();
  acompanharExclusoes(atualizar);
}}

Acesso.exigir('admin').then(abrirAdministracao);
""" + _JS_FILTRO_DATA + _JS_FILTRO_MOTORISTA + _JS_MAPA_GERAL + """
</script>
<script src="{site_rel}caminhoes.js"></script>
</body>
</html>
"""


_ANALISTA_TEMPLATE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
{icones}
<title>Painel do analista</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
<style>{estilo}</style>
</head>
<body class="bloqueado">
<header>
  <a class="topo-logo" href="{raiz_rel}index.html"><img src="{site_rel}assets/logo-og.png" width="240" height="166" alt="OG Distribuidora de Bebidas"></a>
  <div>
    <h1>Painel do analista</h1>
    <div class="sub">Rotas de {data_atual_br}</div>
  </div>
</header>
""" + _HTML_FILTRO_DATA + _HTML_FILTRO_MOTORISTA + _HTML_MAPA_GERAL + """<main>
  <h2 class="secao-titulo">Ajustar rotas de hoje</h2>
  <div id="listaAjustes"></div>
</main>
<footer><div class="marca">{marca}</div></footer>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="{site_rel}nomes-no-mapa.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js"></script>
<script src="https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js"></script>
<script src="{site_rel}acesso.js"></script>
<script>
const NUMERO_MIN = {numero_min};
const NUMERO_MAX = {numero_max};
const DATA_ISO = '{data_atual_iso}';
const DIA_BANCO = '{dia_banco}';  // o dia no Firestore, por revenda (ver revendas.py)
const ROTAS_HOJE = {rotas_hoje_json};
const ORIGEM_GERAL = {origem_json};

let db = null;
try {{
  firebase.initializeApp({firebase_config_json});
  db = firebase.firestore();
}} catch (e) {{
  console.error(e);
}}

function aplicarFiltroMotorista(id) {{
  document.querySelectorAll('.ajuste-rota').forEach(card => {{
    card.style.display = (!id || card.dataset.rotaId === id) ? '' : 'none';
  }});
}}
function gruposParaMapa(idFiltro) {{
  return ROTAS_HOJE.filter(r => !foiExcluida(r) && (!idFiltro || r.id === idFiltro)).map(r => ({{ id: r.id, rotulo: r.rotulo, paradas: r.paradas }}));
}}
popularFiltroMotorista(ROTAS_HOJE);

{js_ajuste_rotas}

Acesso.exigir('analista').then(() => {{
  carregarAjustes();
  acompanharExclusoes();
}});
""" + _JS_FILTRO_DATA + _JS_FILTRO_MOTORISTA + _JS_MAPA_GERAL + """
</script>
</body>
</html>
"""


def _json_script(dados) -> str:
    """JSON para dentro de <script>: um "</script>" num nome fecharia a tag."""
    return json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")


def paginas_por_rota(resultados: dict[str, ResultadoRota]) -> dict[str, str]:
    """Nome da pagina (sem .html) de cada rota, unico no dia: placa/motorista,
    com -2, -3... quando a mesma combinacao faz mais de uma rota."""
    paginas: dict[str, str] = {}
    usados: dict[str, int] = {}
    for rota in sorted(resultados):
        base = _slug(rotulo_rota(resultados[rota]))
        usados[base] = usados.get(base, 0) + 1
        paginas[rota] = base if usados[base] == 1 else f"{base}-{usados[base]}"
    return paginas


def chave_exclusao(rota: str, pagina: str) -> str:
    """Como o painel administrativo identifica a rota que excluiu: o romaneio.
    Nos arquivos do Google Drive (reserva), a pagina: o PathFind troca os
    codigos RTxxxxxx entre caminhoes quando exporta o mesmo dia de novo."""
    return pagina if rota.startswith("RT") else rota


def _chaves_repetidas(resultados: dict[str, ResultadoRota]) -> set[str]:
    """Clientes que estao em mais de uma carga do dia."""
    vezes = Counter(p.entrega.codigo_cliente for r in resultados.values() for p in r.ordem_otimizada)
    return {codigo for codigo, n in vezes.items() if n > 1}


def _rotas_hoje_json(resultados: dict[str, ResultadoRota]) -> list[dict]:
    """Estrutura das rotas do dia usada pelas telas de gestao (painel, admin
    e analista): id estavel da rota, rotulo, veiculo/motorista originais e a
    lista de paradas (seq/codigo/cliente/lat/lon/notas por pedido) -- inclui coordenadas pra
    poder desenhar tanto o formulario de ajuste quanto o mapa combinado. Quem
    esta' em mais de uma carga leva tambem os pedidos, para o aviso."""
    paginas = paginas_por_rota(resultados)
    repetidos = _chaves_repetidas(resultados)
    return [
        {
            "id": resultado.rota,
            "pagina": paginas[rota],
            "exclusao": chave_exclusao(resultado.rota, paginas[rota]),
            "rotulo": rotulo_rota(resultado),
            "veiculo": veiculo_atual(resultado),
            "motorista_numero": numero_motorista(resultado),
            "paradas": [
                {
                    "seq": p.sequencia,
                    "codigo": p.entrega.codigo_cliente,
                    "cliente": p.entrega.cliente,
                    "lat": p.entrega.latitude,
                    "lon": p.entrega.longitude,
                    **({"notas": p.entrega.notas} if p.entrega.notas else {}),
                    **({"vendedores": p.entrega.vendedores} if p.entrega.codigo_cliente in repetidos else {}),
                }
                for p in resultado.ordem_otimizada
            ],
        }
        for rota, resultado in sorted(resultados.items())
    ]


def gerar_admin(
    resultados: dict[str, ResultadoRota],
    docs_dir: str,
    data_iso: str,
    data_br: str,
    origem_lat: float,
    origem_lon: float,
    manifest_rel: str,
    historico_base_rel: str,
    hoje_rel: str,
    revenda: Revenda = ARAGUAINA,
) -> None:
    """Gera admin.html: pagina so' para o perfil adm, onde da
    pra excluir e recolocar rotas e ajustar
    manualmente (motorista, veiculo, ordem de visita, exclusao de parada, mensagem) as rotas do dia. Escrita tanto na
    copia "de hoje" quanto arquivada, por isso recebe os mesmos parametros
    de caminho relativo que _gerar_paginas ja usa pro filtro de data."""
    html_admin = _ADMIN_TEMPLATE.format(
        estilo=_ESTILO,
        icones=_icones(_raiz_rel(hoje_rel), _site_rel(_raiz_rel(hoje_rel), revenda), instalavel=False),
        raiz_rel=_raiz_rel(hoje_rel),
        site_rel=_site_rel(_raiz_rel(hoje_rel), revenda),
        marca=MARCA,
        numero_min=revenda.motorista_min,
        numero_max=revenda.motorista_max,
        data_atual_iso=data_iso,
        dia_banco=revenda.dia_banco(data_iso),
        data_atual_br=data_br,
        rotas_hoje_json=_json_script(_rotas_hoje_json(resultados)),
        origem_json=json.dumps({"lat": origem_lat, "lon": origem_lon}),
        firebase_config_json=json.dumps(FIREBASE_CONFIG),
        firestore_colecao=FIRESTORE_COLECAO_STATUS,
        js_ajuste_rotas=_JS_AJUSTE_ROTAS_RENDERED,
        manifest_rel=manifest_rel,
        historico_base_rel=historico_base_rel,
        hoje_rel=hoje_rel,
        arquivo_destino="admin.html",
    )
    with open(os.path.join(docs_dir, "admin.html"), "w", encoding="utf-8") as f:
        f.write(html_admin)


def gerar_analista(
    resultados: dict[str, ResultadoRota],
    docs_dir: str,
    data_iso: str,
    data_br: str,
    origem_lat: float,
    origem_lon: float,
    manifest_rel: str,
    historico_base_rel: str,
    hoje_rel: str,
    revenda: Revenda = ARAGUAINA,
) -> None:
    """Gera analista.html: mesma tela de ajuste de rotas do admin.html
    (motorista, veiculo, ordem, exclusao, mensagem), para os perfis analista
    e adm. Escrita tanto na copia "de hoje" quanto arquivada,
    mesmo padrao de _gerar_paginas."""
    html_analista = _ANALISTA_TEMPLATE.format(
        estilo=_ESTILO,
        icones=_icones(_raiz_rel(hoje_rel), _site_rel(_raiz_rel(hoje_rel), revenda), instalavel=False),
        raiz_rel=_raiz_rel(hoje_rel),
        site_rel=_site_rel(_raiz_rel(hoje_rel), revenda),
        marca=MARCA,
        numero_min=revenda.motorista_min,
        numero_max=revenda.motorista_max,
        data_atual_iso=data_iso,
        dia_banco=revenda.dia_banco(data_iso),
        data_atual_br=data_br,
        rotas_hoje_json=_json_script(_rotas_hoje_json(resultados)),
        origem_json=json.dumps({"lat": origem_lat, "lon": origem_lon}),
        firebase_config_json=json.dumps(FIREBASE_CONFIG),
        firestore_colecao=FIRESTORE_COLECAO_STATUS,
        js_ajuste_rotas=_JS_AJUSTE_ROTAS_RENDERED,
        manifest_rel=manifest_rel,
        historico_base_rel=historico_base_rel,
        hoje_rel=hoje_rel,
        arquivo_destino="analista.html",
    )
    with open(os.path.join(docs_dir, "analista.html"), "w", encoding="utf-8") as f:
        f.write(html_analista)


def gerar_painel(
    resultados: dict[str, ResultadoRota],
    docs_dir: str,
    data_iso: str,
    data_br: str,
    gerado_em: str,
    origem_lat: float,
    origem_lon: float,
    manifest_rel: str,
    historico_base_rel: str,
    hoje_rel: str,
    revenda: Revenda = ARAGUAINA,
) -> None:
    """Gera painel.html (controlador) e vendas.html (supervisor de vendas), com o status de
    entrega de TODAS as rotas do dia, atualizando sozinha em tempo real
    (Firestore onSnapshot) conforme os motoristas forem marcando. Escrita
    tanto na copia "de hoje" (docs/) quanto arquivada
    (docs/historico/<data>/), por isso recebe os mesmos parametros de
    caminho relativo que _gerar_paginas ja usa pro filtro de data."""
    # Os dois paineis: o do controlador (muda motorista, placa e avisos) e o do
    # supervisor de vendas (so' acompanha).
    for arquivo, titulo, template in (
        ("painel.html", "Painel do controlador", _PAINEL_TEMPLATE),
        ("vendas.html", "Painel do supervisor de vendas", _VENDAS_TEMPLATE),
    ):
        pagina = template.format(
            titulo_painel=titulo,
            estilo=_ESTILO,
            numero_min=revenda.motorista_min,
            numero_max=revenda.motorista_max,
            icones=_icones(_raiz_rel(hoje_rel), _site_rel(_raiz_rel(hoje_rel), revenda), instalavel=False),
            raiz_rel=_raiz_rel(hoje_rel),
            site_rel=_site_rel(_raiz_rel(hoje_rel), revenda),
            marca=MARCA,
            data_atual_iso=data_iso,
            dia_banco=revenda.dia_banco(data_iso),
            data_atual_br=data_br,
            rotas_json=_json_script(_rotas_hoje_json(resultados)),
            origem_json=json.dumps({"lat": origem_lat, "lon": origem_lon}),
            firebase_config_json=json.dumps(FIREBASE_CONFIG),
            firestore_colecao=FIRESTORE_COLECAO_STATUS,
            firestore_colecao_ajustes=FIRESTORE_COLECAO_AJUSTES,
            firestore_colecao_fim=FIRESTORE_COLECAO_FIM,
            manifest_rel=manifest_rel,
            historico_base_rel=historico_base_rel,
            hoje_rel=_raiz_rel(hoje_rel) + arquivo,
            arquivo_destino=arquivo,
        )
        with open(os.path.join(docs_dir, arquivo), "w", encoding="utf-8") as f:
            f.write(pagina)


_CODIGO_MOTORISTA_RE = re.compile(r"(\d+)")


def rotulo_rota(resultado: ResultadoRota) -> str:
    """Rotulo mostrado ao motorista: placa do veiculo + codigo do motorista
    (ex: 'TVA-5A26 - Motorista 729'), em vez do codigo interno da rota
    (RTxxxxxx), que nao significa nada pra quem esta dirigindo."""
    if not resultado.ordem_otimizada:
        return resultado.rota
    primeira = resultado.ordem_otimizada[0].entrega
    placa = primeira.veiculo or "Veiculo"
    codigo_m = _CODIGO_MOTORISTA_RE.search(primeira.motorista_nome or "")
    if codigo_m:
        return f"{placa} - Motorista {codigo_m.group(1)}"
    return f"{placa} - Sem motorista definido"


def numero_motorista(resultado: ResultadoRota) -> str | None:
    """Numero do motorista dessa rota (ex: '720'), ou None se
    a rota nao tiver motorista definido."""
    if not resultado.ordem_otimizada:
        return None
    primeira = resultado.ordem_otimizada[0].entrega
    codigo_m = _CODIGO_MOTORISTA_RE.search(primeira.motorista_nome or "")
    return codigo_m.group(1) if codigo_m else None


def veiculo_atual(resultado: ResultadoRota) -> str | None:
    """Placa do veiculo original dessa rota (segundo o PathFind), usada como
    base pro ajuste manual poder mostrar/trocar a partir do valor atual."""
    if not resultado.ordem_otimizada:
        return None
    return resultado.ordem_otimizada[0].entrega.veiculo or None


def _slug(texto: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", texto).strip("-")
    return slug or "rota"


def _resultado_para_paradas(resultado: ResultadoRota, repetidos: set[str] = frozenset()) -> list[dict]:
    """"chave" e' o codigo da marcacao do cliente que esta' em mais de uma carga
    (ver CHAVES no template). As regras do banco aceitam ate' 20 caracteres."""
    def chave(codigo: str) -> dict:
        texto = f"{resultado.rota}-{codigo}"
        return {"chave": texto} if codigo in repetidos and re.fullmatch(r"[0-9A-Za-z-]{1,20}", texto) else {}

    return [
        {
            **chave(p.entrega.codigo_cliente),
            "seq": p.sequencia,
            "codigo": p.entrega.codigo_cliente,
            "pedido": p.entrega.pedido_num,
            "cliente": p.entrega.cliente,
            "endereco": p.entrega.endereco,
            "lat": p.entrega.latitude,
            "lon": p.entrega.longitude,
            "dist_anterior_km": p.distancia_desde_anterior_km,
            "dist_proxima_km": p.distancia_ate_proxima_km,
            "vendedores": p.entrega.vendedores,
            **({"notas": p.entrega.notas} if p.entrega.notas else {}),
            "telefones": p.entrega.telefones,
        }
        for p in resultado.ordem_otimizada
    ]


def _gerar_paginas(
    resultados: dict[str, ResultadoRota],
    base_dir: str,
    origem_lat: float,
    origem_lon: float,
    gerado_em: str,
    titulo_pagina: str,
    manifest_rel: str,
    historico_base_rel: str,
    hoje_rel: str,
    data_atual_iso: str,
    data_atual_br: str,
    avisos_rotas: dict[str, str] | None = None,
    aviso_lista: str = "",
    contatos: dict[str, str] | None = None,
    revenda: Revenda = ARAGUAINA,
) -> list[str]:
    """Escreve <base_dir>/index.html e <base_dir>/rotas/*.html. Usada tanto
    para a pagina 'de hoje' (docs/) quanto para a copia arquivada
    (docs/historico/<data>/)."""
    rotas_dir = os.path.join(base_dir, "rotas")
    os.makedirs(rotas_dir, exist_ok=True)

    # Limpa paginas de rotas de execucoes anteriores nesta mesma pasta: como
    # o nome do arquivo depende da placa/motorista (que pode mudar de rota
    # pra rota), sem isso paginas antigas ficariam "orfas" (publicadas, mas
    # sem link nenhum apontando pra elas).
    for nome in os.listdir(rotas_dir):
        if nome.endswith(".html"):
            os.remove(os.path.join(rotas_dir, nome))

    arquivos_gerados = []
    origem_json = json.dumps({"lat": origem_lat, "lon": origem_lon})

    raiz_rel = _raiz_rel(hoje_rel)
    site_rel = _site_rel(raiz_rel, revenda)
    itens_index = []
    paginas = paginas_por_rota(resultados)
    repetidos = _chaves_repetidas(resultados)
    for rota in sorted(resultados):
        resultado = resultados[rota]
        rotulo = rotulo_rota(resultado)
        slug = paginas[rota]
        paradas = _resultado_para_paradas(resultado, repetidos)

        aviso_linha_reta = (
            '<div class="aviso-linha-reta">Não foi possível calcular a distância real de '
            'estrada agora (serviço indisponível); os valores abaixo são em linha reta, '
            'menos precisos que o normal.</div>\n'
        ) if not resultado.usou_distancia_real else ""
        aviso_linha_reta += (avisos_rotas or {}).get(rota, "")

        numero_mot = numero_motorista(resultado)
        veiculo_orig = veiculo_atual(resultado)
        html_rota = _ROTA_TEMPLATE.format(
            rotulo=rotulo,
            icones=_icones("../" + raiz_rel, "../" + site_rel, instalavel=True),
            raiz_rel="../" + raiz_rel,
            site_rel="../" + site_rel,
            rotulo_json=json.dumps(rotulo, ensure_ascii=False),
            estilo=_ESTILO,
            marca=MARCA,
            gerado_em=gerado_em,
            aviso_linha_reta=aviso_linha_reta,
            dist_otimizada=resultado.distancia_total_otimizada_km,
            dist_origem_primeira=resultado.distancia_origem_primeira_km,
            dist_retorno=resultado.distancia_retorno_km,
            paradas_json=_json_script(paradas),
            origem_json=origem_json,
            supervisor=revenda.supervisor,
            revenda_sub=f"{revenda.nome} &middot; " if revenda.pasta else "",
            telefones_aviso_json=json.dumps({c: t for c, t in sorted((contatos or {}).items())
                                             if c == revenda.supervisor or any(c in p["vendedores"] for p in paradas)}),
            tracado_ida_json=json.dumps(resultado.tracado_ida),
            tracado_volta_json=json.dumps(resultado.tracado_volta),
            data_atual_iso=data_atual_iso,
            dia_banco=revenda.dia_banco(data_atual_iso),
            data_atual_br=data_atual_br,
            firebase_config_json=json.dumps(FIREBASE_CONFIG),
            firestore_colecao=FIRESTORE_COLECAO_STATUS,
            firestore_colecao_ajustes=FIRESTORE_COLECAO_AJUSTES,
            numero_motorista_json=json.dumps(numero_mot),
            rota_id_json=json.dumps(resultado.rota, ensure_ascii=False),
            veiculo_json=json.dumps(veiculo_orig, ensure_ascii=False),
            pagina_json=json.dumps(slug, ensure_ascii=False),
            exclusao_json=json.dumps(chave_exclusao(resultado.rota, slug), ensure_ascii=False),
        )
        caminho_rota = os.path.join(rotas_dir, f"{slug}.html")
        with open(caminho_rota, "w", encoding="utf-8") as f:
            f.write(html_rota)
        arquivos_gerados.append(os.path.join("rotas", f"{slug}.html"))

        itens_index.append(
            _item_lista(slug, rotulo, len(paradas), f"{resultado.distancia_total_otimizada_km:.1f}", rota,
                        chave_exclusao(rota, slug))
        )

    html_index = _INDEX_TEMPLATE.format(
        estilo=_ESTILO,
        icones=_icones(_raiz_rel(hoje_rel), _site_rel(_raiz_rel(hoje_rel), revenda), instalavel=True),
        raiz_rel=_raiz_rel(hoje_rel),
        site_rel=_site_rel(_raiz_rel(hoje_rel), revenda),
        marca=MARCA,
        gerado_em=gerado_em,
        titulo_pagina=titulo_pagina,
        itens="\n    ".join(itens_index),
        manifest_rel=manifest_rel,
        historico_base_rel=historico_base_rel,
        hoje_rel=hoje_rel,
        data_atual_iso=data_atual_iso,
        dia_banco=revenda.dia_banco(data_atual_iso),
        data_atual_br=data_atual_br,
        aviso_lista=aviso_lista,
        firebase_config_json=json.dumps(FIREBASE_CONFIG),
        firestore_colecao_ajustes=FIRESTORE_COLECAO_AJUSTES,
        arquivo_destino="index.html",
    )
    caminho_index = os.path.join(base_dir, "index.html")
    with open(caminho_index, "w", encoding="utf-8") as f:
        f.write(html_index)
    arquivos_gerados.append("index.html")

    return arquivos_gerados


def _ler_manifest(historico_dir: str) -> list[dict]:
    caminho = os.path.join(historico_dir, "manifest.json")
    if not os.path.isfile(caminho):
        return []
    with open(caminho, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _atualizar_manifest(historico_dir: str, data_iso: str, data_br: str, gerado_em: str, total_rotas: int) -> None:
    caminho = os.path.join(historico_dir, "manifest.json")
    dias = _ler_manifest(historico_dir)
    dias = [d for d in dias if d.get("data") != data_iso]
    dias.append({"data": data_iso, "data_br": data_br, "rotas": total_rotas, "gerado_em": gerado_em})
    dias.sort(key=lambda d: d["data"], reverse=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dias, f, ensure_ascii=False, indent=2)


def gerar_site(
    resultados: dict[str, ResultadoRota],
    docs_dir: str,
    origem_lat: float,
    origem_lon: float,
    data_referencia: date | None = None,
    tela_inicial: bool | None = None,
    avisos_rotas: dict[str, str] | None = None,
    aviso_lista: str = "",
    contatos: dict[str, str] | None = None,
    revenda: Revenda = ARAGUAINA,
) -> list[str]:
    """Gera a pagina 'de hoje' (docs/index.html e docs/rotas/*.html -- o link
    fixo que os motoristas devem usar todo dia) e uma copia arquivada em
    docs/historico/<AAAA-MM-DD>/, alimentando o filtro de data da pagina
    inicial. Retorna a lista de arquivos gerados (paths relativos a
    docs_dir), util para o watcher decidir o que commitar.

    `data_referencia` e' a data REAL a que os dados se referem (normalmente
    extraida do nome do arquivo do PathFind pelo watcher, ex:
    "rastro_rotas_22-07-2026.txt" -> 22/07/2026) -- nao a data em que o
    script rodou. Isso importa quando dois arquivos de dias diferentes sao
    processados no mesmo dia (ex: um atrasado); sem essa distincao, os dois
    cairiam no mesmo dia do historico e um sobrescreveria o outro. Se nao
    for informada, usa a data de hoje (uso direto/testes).

    A pagina "de hoje" (docs/index.html, o link fixo que os motoristas usam)
    SO e' atualizada se `data_referencia` for a maior data ja vista ate agora
    (olhando o manifest do historico). Isso evita que, ao processar um
    arquivo atrasado/antigo depois de um mais recente, a pagina "de hoje"
    volte a mostrar dados velhos -- ela sempre reflete a data mais nova
    conhecida, nao "o ultimo arquivo processado". `tela_inicial` decide isso
    por fora (True/False), quando quem chama tem outra regra.

    `avisos_rotas` (por rota) e `aviso_lista` sao HTML pronto, mostrado no topo
    da rota e da lista de rotas. `contatos` (codigo -> telefone) sao os numeros
    dos botoes de avisar o vendedor e o supervisor."""
    agora = datetime.now()
    gerado_em = agora.strftime("%d/%m/%Y %H:%M")
    data_ref = data_referencia or agora.date()
    data_iso = data_ref.strftime("%Y-%m-%d")
    data_br = data_ref.strftime("%d/%m/%Y")

    historico_dir = os.path.join(docs_dir, "historico")
    dia_dir = os.path.join(historico_dir, data_iso)
    os.makedirs(historico_dir, exist_ok=True)

    manifest_atual = _ler_manifest(historico_dir)
    maior_data_existente = max((d.get("data", "") for d in manifest_atual), default="")
    e_a_mais_recente = data_iso >= maior_data_existente if tela_inicial is None else tela_inicial

    arquivos_gerados = []

    # Pagina "de hoje": link fixo que nao muda de endereco dia a dia. So
    # atualiza se esta for a data mais recente conhecida (ver docstring).
    if e_a_mais_recente:
        arquivos_hoje = _gerar_paginas(
            resultados, docs_dir, origem_lat, origem_lon, gerado_em,
            titulo_pagina="Rotas do dia",
            manifest_rel="historico/manifest.json",
            historico_base_rel="historico/",
            hoje_rel="index.html",
            data_atual_iso=data_iso,
            data_atual_br=data_br,
            avisos_rotas=avisos_rotas,
            aviso_lista=aviso_lista,
            contatos=contatos,
            revenda=revenda,
        )
        arquivos_gerados.extend(arquivos_hoje)

        gerar_painel(
            resultados, docs_dir, data_iso, data_br, gerado_em, origem_lat, origem_lon,
            manifest_rel="historico/manifest.json",
            historico_base_rel="historico/",
            hoje_rel="painel.html",
            revenda=revenda,
        )
        arquivos_gerados += ["painel.html", "vendas.html"]

        gerar_admin(
            resultados, docs_dir, data_iso, data_br, origem_lat, origem_lon,
            manifest_rel="historico/manifest.json",
            historico_base_rel="historico/",
            hoje_rel="admin.html",
            revenda=revenda,
        )
        arquivos_gerados.append("admin.html")

        gerar_analista(
            resultados, docs_dir, data_iso, data_br, origem_lat, origem_lon,
            manifest_rel="historico/manifest.json",
            historico_base_rel="historico/",
            hoje_rel="analista.html",
            revenda=revenda,
        )
        arquivos_gerados.append("analista.html")

    # Copia arquivada do dia, para o filtro de data poder consultar depois.
    # painel/admin/analista tambem passam a existir por dia (nao so' "de
    # hoje"), pra dar pro supervisor/admin/analista olhar um dia anterior.
    arquivos_dia = _gerar_paginas(
        resultados, dia_dir, origem_lat, origem_lon, gerado_em,
        titulo_pagina=f"Rotas de {data_br}",
        manifest_rel="../manifest.json",
        historico_base_rel="../",
        hoje_rel="../../index.html",
        data_atual_iso=data_iso,
        data_atual_br=data_br,
        avisos_rotas=avisos_rotas,
        aviso_lista=aviso_lista,
        contatos=contatos,
        revenda=revenda,
    )
    arquivos_gerados.extend(os.path.join("historico", data_iso, a) for a in arquivos_dia)

    gerar_painel(
        resultados, dia_dir, data_iso, data_br, gerado_em, origem_lat, origem_lon,
        manifest_rel="../manifest.json",
        historico_base_rel="../",
        hoje_rel="../../painel.html",
        revenda=revenda,
    )
    arquivos_gerados += [os.path.join("historico", data_iso, a) for a in ("painel.html", "vendas.html")]

    gerar_admin(
        resultados, dia_dir, data_iso, data_br, origem_lat, origem_lon,
        manifest_rel="../manifest.json",
        historico_base_rel="../",
        hoje_rel="../../admin.html",
        revenda=revenda,
    )
    arquivos_gerados.append(os.path.join("historico", data_iso, "admin.html"))

    gerar_analista(
        resultados, dia_dir, data_iso, data_br, origem_lat, origem_lon,
        manifest_rel="../manifest.json",
        historico_base_rel="../",
        hoje_rel="../../analista.html",
        revenda=revenda,
    )
    arquivos_gerados.append(os.path.join("historico", data_iso, "analista.html"))

    _atualizar_manifest(historico_dir, data_iso, data_br, gerado_em, len(resultados))
    arquivos_gerados.append(os.path.join("historico", "manifest.json"))

    return arquivos_gerados
