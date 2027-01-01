// Abre os paineis do Rota Certa dentro do SharePoint. Cada tela roda numa moldura
// (iframe) em branco, da mesma origem, montada aqui: o visual e o codigo sao os do
// site, e a pagina do SharePoint fica intacta embaixo. Os enderecos continuam
// sendo os do site, so' que de mentira: o que e' painel abre aqui, com as rotas
// lidas da pasta do SharePoint; o que e' do motorista abre no site, em outra aba.
import firebase from 'firebase/compat/app';
import 'firebase/compat/firestore';
import 'firebase/compat/auth';
import * as telas from './gerado/telas.js';

const RAIZ = 'https://alvarodyego.github.io/rotacerta-googledrive/';
const REVENDAS = [['', 'Araguaína', '3674'], ['guarai/', 'Guaraí', '3675'], ['araguatins/', 'Araguatins', '2737']];
// O supervisor de vendas ve so' a propria revenda, e so' as entregas.
const DO_SUPERVISOR = { 100: '', 400: '', 200: 'guarai/', 300: 'araguatins/' };
const TITULOS = { painel: 'Painel do controlador', vendas: 'Supervisor de vendas' };
const ENDERECO = /^((?:guarai|araguatins)\/)?(?:historico\/(\d{4}-\d\d-\d\d)\/)?(index|painel|vendas|admin|analista)?(?:\.html)?$/;
const SETA = '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7"/></svg>';
// Cara de aplicativo: uma barra so' em cima, a da propria tela, com o Voltar
// nela; toque que responde; telas que entram pelo lado. O resto vem do site.
const CSS_APP = `
html { -webkit-tap-highlight-color: transparent; -webkit-text-size-adjust: 100%; overscroll-behavior: none; }
html header .voltar-topo, html .acesso-menu > .menu-voltar { display: none !important; }
html body.bloqueado > header:not(.bloqueio) { display: flex !important; }
html header h1, html header .sub { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
html header .og-volta { cursor: pointer; }
html button, html summary, html .acesso-menu a, html ul.lista-rotas a, html ul.rotas-outra a, html .rota-linha, html .marcada { touch-action: manipulation; -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
html button:not(:disabled):active, html .acesso-menu a:active, html ul.lista-rotas a:active, html ul.rotas-outra a:active, html .rota-linha:active, html .marcadas .marcada:active { opacity: .6; }
html .acesso-tela { top: 64px; background: var(--fundo); }
html .og-gestao { display: block; box-sizing: border-box; width: calc(100% - 24px); max-width: 696px; min-height: 48px; margin: 16px auto 0; border: 1px solid var(--borda); border-radius: 12px; background: #fff; color: var(--verde); font: inherit; font-weight: 600; cursor: pointer; }
html .marcadas:focus { outline: none; }
html .og-gestao[hidden] { display: none; }
@media (max-width: 719px) {
  html .acesso-tela { align-items: flex-start; padding: 28px 20px; }
  html .acesso-tela form { margin: 0 auto; padding: 0; border: 0; background: none; }
}
@media (max-width: 1279px) { html .marcadas { top: 64px; } }
@media (min-width: 1280px) {
  html header .og-volta { border: 1px solid var(--borda); background: #fff; color: var(--verde-escuro); }
  html .acesso-tela { top: 92px; }
  html .marcadas { top: 0; }
}
@media (prefers-reduced-motion: no-preference) {
  html .acesso-menu.aberto .menu-folha { animation: og-folha .22s ease-out; }
  @keyframes og-folha { from { transform: translateY(40px); opacity: 0; } }
}
@media (min-width: 1280px) { html .acesso-menu.aberto .menu-folha { animation: none; } }
/* computador: ocupa a largura toda, e o mapa ao lado da lista cresce junto */
@media (min-width: 1380px) {
  html.painel header, html .conteudo { max-width: none; }
  html.painel .filtros { margin-right: 28px; }
  html .palco.ao-lado { grid-template-columns: minmax(0, 1fr) minmax(380px, 42%); }
  html .palco.ao-lado .mapa-geral { max-height: none; }
}`;
const br = dia => dia.split('-').reverse().join('/');

// opcoes: { entregas: pasta ConfirmacoesEntrega, conta: nome da conta, ler(caminho) -> Response, inicio: pasta da revenda da pagina, aoFechar }
export async function abrirPaineis(opcoes) {
  const supervisor = /^supervisor\s*0*(\d+)\b/i.exec(String(opcoes.conta || '').trim());
  const indices = new Map(), dias = new Map();
  const lerJson = async caminho => {
    const r = await opcoes.ler(caminho);
    if (r.status === 404 || r.status === 403 || r.status === 401) return null;
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  };
  const pastaDe = codigo => opcoes.entregas + '/' + codigo + '/GERAL/ROTAS/';
  const lerIndice = async ([pasta, , codigo]) => {
    const i = await lerJson(pastaDe(codigo) + 'DIAS.json');
    if (i) indices.set(pasta, i); else indices.delete(pasta);
  };
  // O dia aberto de novo e' relido: a rota pode ter mudado.
  const lerDia = async (pasta, dia) => {
    const indice = indices.get(pasta), item = indice && indice.dias.find(d => d.data === dia);
    if (!item) return null;
    const chave = pasta + dia + item.resumo;
    if (!dias.has(chave)) dias.set(chave, lerJson(pastaDe(REVENDAS.find(r => r[0] === pasta)[2]) + dia + '.json').catch(e => { dias.delete(chave); throw e; }));
    return dias.get(chave);
  };

  await Promise.all(REVENDAS.map(lerIndice));
  let revendas = REVENDAS.filter(r => indices.has(r[0]));
  const preso = supervisor ? DO_SUPERVISOR[supervisor[1]] : null;
  if (supervisor) revendas = revendas.filter(r => r[0] === preso);
  if (!revendas.length) throw Object.assign(new Error('sem acesso'), { semAcesso: true });
  let chaveCaminhoes = null;
  const lerChave = async () => {
    if (preso !== null) return '';
    if (!chaveCaminhoes) chaveCaminhoes = lerJson(opcoes.entregas + '/3674/GERAL/LOCALIZACAO/ao-vivo.json')
      .then(c => c && /^[\w-]{20,200}$/.test(c.chave || '') ? c.chave : '').catch(() => { chaveCaminhoes = null; return ''; });
    return chaveCaminhoes;
  };

  // ---- a tela por cima da pagina ----
  const sobre = document.createElement('div');
  sobre.className = 'og-paineis';
  sobre.setAttribute('role', 'dialog');
  sobre.setAttribute('aria-label', 'Painéis de rota');
  sobre.innerHTML = '<style>.og-paineis{position:fixed;inset:0;z-index:1000000;display:flex;flex-direction:column;box-sizing:border-box;padding:env(safe-area-inset-top) 0 env(safe-area-inset-bottom);background:linear-gradient(#06432a 50%,#fff 50%);font:400 15px/1.3 system-ui,"Segoe UI",sans-serif;color:#14201a;-webkit-tap-highlight-color:transparent}' +
    '.og-paineis .og-p-tela{position:relative;flex:1;min-height:0;overflow:hidden;background:#f2f5f3}.og-paineis iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:#f2f5f3}' +
    // Enquanto a tela nao chega: a mesma barra, e o desenho do que vem.
    '.og-paineis .og-p-barra{box-sizing:border-box;display:flex;align-items:center;gap:12px;min-height:64px;padding:10px 12px;background:#06432a;color:#fff}.og-paineis .og-p-barra b{font-size:17px}' +
    '.og-paineis .og-p-volta{display:flex;align-items:center;justify-content:center;width:44px;height:44px;padding:0;border:0;border-radius:10px;background:rgba(255,255,255,.12);color:#fff;cursor:pointer}' +
    '.og-paineis .og-p-vazio{max-width:696px;margin:0 auto;padding:14px 12px}.og-paineis .og-p-vazio i{display:block;height:44px;margin-bottom:12px;border-radius:14px;background:#e2e9e5}.og-paineis .og-p-vazio i:nth-child(2){height:146px}.og-paineis .og-p-vazio i:nth-child(n+3){height:66px}' +
    '.og-paineis .og-p-aviso{margin:0;padding:48px 24px;text-align:center;color:#56635c}.og-paineis .og-p-aviso button{display:block;min-height:48px;margin:16px auto 0;padding:0 24px;border:0;border-radius:10px;background:#0a6b41;color:#fff;font:inherit;font-weight:600;cursor:pointer}' +
    '.og-paineis button:focus-visible{outline:3px solid #ffd54a;outline-offset:1px}.og-paineis button:active{opacity:.6}.og-paineis [hidden]{display:none}' +
    '@media (prefers-reduced-motion:no-preference){.og-paineis{animation:og-p-abre .22s ease-out}.og-paineis .og-p-vazio i{animation:og-p-pulsa 1s ease-in-out infinite alternate}.og-paineis iframe.vai{animation:og-p-vai .2s ease-out}.og-paineis iframe.volta{animation:og-p-volta .2s ease-out}' +
    '@keyframes og-p-abre{from{transform:translateY(24px);opacity:0}}@keyframes og-p-pulsa{to{opacity:.45}}@keyframes og-p-vai{from{transform:translateX(32px);opacity:0}}@keyframes og-p-volta{from{transform:translateX(-32px);opacity:0}}}</style>' +
    '<div class="og-p-tela"><div class="og-p-barra"><button type="button" class="og-p-volta" aria-label="Voltar">' + SETA + '</button><b>Painéis de rota</b></div>' +
    '<div class="og-p-vazio" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div><p class="og-p-aviso" role="status" hidden></p></div>';
  const palco = sobre.querySelector('.og-p-tela'), aviso = sobre.querySelector('.og-p-aviso'), vazio = sobre.querySelector('.og-p-vazio');
  // Sem texto: esta' carregando. Com texto: o recado, no lugar do desenho.
  const avisar = texto => { aviso.textContent = texto; aviso.hidden = !texto; vazio.hidden = !!texto; };
  // A barra de cima do celular fica da cor da tela enquanto os paineis estao abertos.
  let cor = document.querySelector('meta[name=theme-color]');
  const corAntes = cor && cor.content;
  if (!cor) { cor = document.createElement('meta'); cor.name = 'theme-color'; document.head.append(cor); }
  cor.content = '#06432a';
  const rolagem = document.documentElement.style.overflow;
  document.documentElement.style.overflow = 'hidden';
  document.body.append(sobre);

  // ---- enderecos e historico de mentira ----
  const entradas = [];
  let moldura = null, janela = null, vez = 0, fechado = false, soltaVolta = null, sentido = '';
  const atual = () => entradas[entradas.length - 1];
  const semHash = u => u.split('#')[0];
  const avisarHash = () => janela.dispatchEvent(new janela.Event('hashchange'));
  function ir(destino, trocarAtual) {
    const u = new URL(destino, atual()).href;
    const casa = u.startsWith(RAIZ) && ENDERECO.exec(decodeURI(new URL(u).pathname.slice(new URL(RAIZ).pathname.length)));
    if (!casa) { window.open(u, '_blank', 'noopener'); return; }
    const soHash = semHash(u) === semHash(atual()) && u !== atual() && u.includes('#');
    const antes = atual();
    if (trocarAtual || u === antes) entradas[entradas.length - 1] = u; else { entradas.push(u); guardarVolta(); }
    if (soHash) avisarHash(); else montar(antes);
  }
  function voltar() {
    if (entradas.length < 2) return;
    sentido = 'volta';
    const de = entradas.pop();
    if (semHash(de) === semHash(atual())) { janela.dispatchEvent(new janela.Event('popstate')); avisarHash(); } else montar(de);
  }
  // Botao da barra de cima: o mesmo que o Voltar do celular.
  const recuar = () => { if (entradas.length > 1) voltar(); else fechar(); };
  // Botao Voltar do celular: volta uma tela dos paineis; na primeira, fecha.
  function guardarVolta() {
    if (soltaVolta || !window.ogEmpilha) return;
    soltaVolta = window.ogEmpilha(() => { soltaVolta = null; if (entradas.length > 1) { voltar(); guardarVolta(); } else fechar(true); });
  }
  const local = {
    get href() { return atual(); }, set href(u) { ir(String(u)); },
    get pathname() { return new URL(atual()).pathname; }, get search() { return new URL(atual()).search; }, get hash() { return new URL(atual()).hash; },
    replace: u => ir(String(u), true), reload: () => montar(atual()), toString: () => atual(),
  };
  const historia = {
    get length() { return entradas.length; }, back: voltar,
    pushState: (e, t, u) => { entradas.push(new URL(u, atual()).href); guardarVolta(); },
    replaceState: (e, t, u) => { entradas[entradas.length - 1] = new URL(u, atual()).href; },
  };
  const guarda = onde => ({
    getItem: k => onde.getItem('rota_' + k), setItem: (k, v) => onde.setItem('rota_' + k, v), removeItem: k => onde.removeItem('rota_' + k),
  });
  const locais = guarda(localStorage), daAba = guarda(sessionStorage);

  // As telas pedem ao site a lista de dias e as rotas; aqui respondem os arquivos.
  async function buscar(pedido, resto) {
    const u = new URL(String(pedido), atual()).href;
    if (!u.startsWith(RAIZ)) return fetch(pedido, resto);
    const [, pasta = '', arquivo] = /^((?:guarai|araguatins)\/)?(.*)$/.exec(decodeURIComponent(u.slice(RAIZ.length).split(/[?#]/)[0]));
    const responder = (texto, status = 200) => new Response(texto, { status });
    if (arquivo === 'historico/manifest.json') return indices.has(pasta) ? responder(JSON.stringify(indices.get(pasta).dias)) : responder('', 404);
    const [, dia, pagina] = /^historico\/(\d{4}-\d\d-\d\d)\/(.*)\.html$/.exec(arquivo) || [];
    const d = dia && await lerDia(pasta, dia);
    if (!d) return responder('', 404);
    if (pagina === 'painel') return responder('const ROTAS = ' + JSON.stringify(d.rotas) + ";\nconst DIA_BANCO = '" + d.dia_banco + "';\n");
    if (pagina === 'index') return responder('<ul class="lista-rotas">' + d.lista + "</ul><!--where('data', '==', '" + d.dia_banco + "')-->");
    const enderecos = d.enderecos[pagina.replace(/^rotas\//, '')] || {};
    return responder('const PARADAS = ' + JSON.stringify(Object.entries(enderecos).map(([codigo, endereco]) => ({ codigo, endereco }))) + ';\n');
  }

  // ---- uma tela ----
  async function montar(referrer) {
    const minha = ++vez;
    await new Promise(ok => setTimeout(ok));  // como no navegador: o clique termina antes de a tela sair
    if (minha !== vez || fechado) return;
    const [, pedida = '', diaPedido, telaPedida] = ENDERECO.exec(new URL(atual()).pathname.slice(new URL(RAIZ).pathname.length));
    let pasta = pedida, tela = telaPedida || 'index';
    if (preso !== null) { pasta = preso; tela = 'vendas'; }
    if (!revendas.some(r => r[0] === pasta)) pasta = revendas[0][0];
    // O endereco sempre diz o que esta' na tela: dele saem a revenda e o dia.
    const depois = new URL(atual());
    entradas[entradas.length - 1] = RAIZ + pasta + (diaPedido ? 'historico/' + diaPedido + '/' : '') + tela + '.html' + depois.search + depois.hash;
    avisar('');
    if (moldura) { moldura.remove(); moldura = janela = null; }
    try {
      await Promise.all(firebase.apps.slice().map(a => a.delete()));
      await lerIndice(REVENDAS.find(r => r[0] === pasta));
      const indice = indices.get(pasta), dia = diaPedido || (indice && indice.inicial);
      const [d, chave] = await Promise.all([indice ? lerDia(pasta, dia) : null, tela === 'painel' || tela === 'admin' ? lerChave() : '']);
      if (minha !== vez || fechado) return;
      if (!d) { avisar(indice ? 'Nenhuma rota em ' + br(dia) + '.' : 'A sua conta não tem acesso às rotas desta revenda.'); return; }
      desenhar({ tela, d, indice, chave, referrer: referrer || '', noHistorico: !!diaPedido });
    } catch (erro) {
      if (minha !== vez || fechado) return;
      console.error('Paineis de rota:', erro);
      avisar('Não foi possível abrir as rotas. Confira a internet.');
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = 'Tentar de novo';
      b.addEventListener('click', () => montar(referrer));
      aviso.append(b);
    }
  }

  function desenhar({ tela, d, indice, chave, referrer, noHistorico }) {
    const campos = { titulo_painel: TITULOS[tela], titulo_pagina: noHistorico ? 'Rotas de ' + br(d.data) : 'Rotas do dia', data_atual_iso: d.data, data_atual_br: br(d.data), dia_banco: d.dia_banco,
      hoje_rel: (noHistorico ? '../../' : '') + tela + '.html', manifest_rel: noHistorico ? '../manifest.json' : 'historico/manifest.json', historico_base_rel: noHistorico ? '../' : 'historico/',
      gerado_em: (indice.dias.find(x => x.data === d.data) || {}).gerado_em || '', numero_min: indice.motorista_min, numero_max: indice.motorista_max,
      rotas_json: d.rotas, rotas_hoje_json: d.rotas, origem_json: d.origem, itens: d.lista, tela: tela + '.html', logo: telas.LOGO };
    const { classe, corpo } = telas.TELAS[tela];
    moldura = document.createElement('iframe');
    moldura.title = TITULOS[tela] || 'Painéis de rota';
    moldura.className = sentido || (referrer ? 'vai' : '');
    sentido = '';
    palco.append(moldura);
    janela = moldura.contentWindow;
    const doc = janela.document, estilos = [telas.ESTILO, tela === 'index' ? '' : telas.LEAFLET_CSS, telas.VISUAL, tela === 'index' ? telas.APP_CSS : '', CSS_APP];
    doc.open();
    doc.write('<!doctype html><html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Rota Certa</title></head><body></body></html>');
    doc.close();
    estilos.filter(Boolean).forEach(css => { const e = doc.createElement('style'); e.textContent = css; doc.head.append(e); });
    doc.body.className = classe;
    doc.body.innerHTML = corpo.replace(/@@(\w+)@@/g, (tudo, campo) => campos[campo]);
    const volta = doc.createElement('button');
    volta.type = 'button';
    volta.className = 'no-topo og-volta';
    volta.setAttribute('aria-label', entradas.length > 1 ? 'Voltar' : 'Voltar ao sistema');
    volta.innerHTML = SETA;
    volta.addEventListener('click', recuar);
    doc.querySelector('header').prepend(volta);
    // Quem acompanha so' as entregas entra na gestao por aqui; o contrario fica na tela da senha.
    const abrir = destino => {
      const u = RAIZ + (indices.has(opcoes.inicio) ? opcoes.inicio : revendas[0][0]) + destino;
      if (entradas.length > 1 && semHash(entradas[entradas.length - 2]) === u) voltar(); else ir(u);
    };
    const entrar = doc.createElement('button');
    entrar.type = 'button';
    entrar.className = 'og-gestao';
    entrar.textContent = 'Entrar na gestão';
    entrar.hidden = true;
    entrar.addEventListener('click', () => abrir('painel.html'));
    doc.querySelector('footer').before(entrar);

    // Os links: painel abre aqui; tela do motorista, senhas e planilha, em outra aba.
    // Fica na janela para rodar por ultimo, depois do que a propria tela decide.
    janela.addEventListener('click', ev => {
      const a = ev.target.closest && ev.target.closest('a[href]');
      if (!a || ev.defaultPrevented || a.target === '_blank') return;
      ev.preventDefault();
      const u = new URL(a.getAttribute('href'), atual()).href;
      if (a.classList.contains('do-motorista') || ev.ctrlKey || ev.metaKey || ev.shiftKey) window.open(u, '_blank', 'noopener'); else ir(u);
    });
    const comum = {};
    ['addEventListener', 'dispatchEvent', 'setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'matchMedia', 'scrollTo', 'confirm', 'alert'].forEach(f => { comum[f] = janela[f].bind(janela); });
    ['Event', 'CustomEvent', 'MutationObserver', 'ResizeObserver', 'Option', 'DOMParser'].forEach(f => { comum[f] = janela[f]; });
    janela.firebase = firebase;
    if (tela !== 'index') {
      comum.L = telas.criarLeaflet(janela, doc, janela.navigator, comum.setTimeout, comum.clearTimeout);
      comum.L.Icon.Default.imagePath = 'data:,';  // todo pino daqui tem desenho proprio
    }
    telas[tela]({
      aoMudar: gestao => { entrar.hidden = tela !== 'vendas' || preso !== null || gestao; },  // entrou ou saiu
      soEntregas: () => abrir('vendas.html'), raiz: RAIZ, revendas: revendas.map(([pasta, nome]) => [pasta, nome]), preso, chave, referrer, logo: telas.LOGO,
      globais: Object.assign(comum, { window: janela, document: doc, location: local, history: historia, localStorage: locais, sessionStorage: daAba, fetch: buscar, firebase }),
    }, campos);
  }

  function fechar(peloVoltar) {
    if (fechado) return;
    fechado = true;
    vez++;
    document.documentElement.style.overflow = rolagem;
    sobre.remove();
    if (corAntes === null) cor.remove(); else cor.content = corAntes;
    firebase.apps.slice().forEach(a => a.delete().catch(() => {}));
    const solta = soltaVolta;
    soltaVolta = null;
    if (solta && peloVoltar !== true) solta();
    if (opcoes.aoFechar) opcoes.aoFechar();
  }
  sobre.querySelector('.og-p-volta').addEventListener('click', recuar);

  // Cada um cai no seu painel: o supervisor no de vendas; a gestao, no do perfil.
  const casa = { controlador: 'painel', analista: 'analista', adm: 'admin' };
  let eu = null;
  try { eu = JSON.parse(locais.getItem('acesso_login')); } catch (e) { /* sem entrada guardada */ }
  const inicio = revendas.some(r => r[0] === opcoes.inicio) ? opcoes.inicio : revendas[0][0];
  entradas.push(RAIZ + inicio + (preso !== null ? 'vendas' : casa[eu && eu.usuario && eu.usuario.perfil] || 'painel') + '.html');
  guardarVolta();
  await montar('');
  return { fechar };
}
