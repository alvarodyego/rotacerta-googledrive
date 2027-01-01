// Entrada com codigo e senha. As senhas ficam no servico "acesso" (Supabase,
// codigo em supabase/acesso/index.ts), so' como resumo: nenhuma tela as le.
// Enquanto a senha individual estiver desligada no painel de senhas, o
// motorista entra sem senha e a gestao usa a senha antiga.
// A gestao tambem recebe daqui a entrada no banco (liberarBanco): sem ela as
// regras do Firestore (firestore.rules) nao deixam ajustar nem excluir rota.
window.Acesso = (function () {
  // A regiao e' a do banco (Sao Paulo): longe dele cada consulta demora mais.
  const SERVICO = 'https://nehrokxgytzigccwmtru.supabase.co/functions/v1/acesso?forceFunctionRegion=sa-east-1';
  // 'supervisor' e' o supervisor de vendas: so' acompanha, por isso nao abre
  // nem a rota, onde da' para marcar entrega.
  const PODE = {
    motorista: ['motorista', 'controlador', 'analista', 'adm'],
    painel: ['controlador', 'adm'],
    vendas: ['supervisor', 'controlador', 'adm'],
    analista: ['analista', 'adm'],
    admin: ['adm'],
    senhas: ['adm'],
  };
  const CASA = { motorista: 'index.html', supervisor: 'vendas.html', controlador: 'painel.html', analista: 'analista.html', adm: 'admin.html' };
  const TITULO = { motorista: 'Rota Certa', painel: 'Painel do controlador', vendas: 'Painel do supervisor de vendas',
    analista: 'Painel do analista', admin: 'Painel ADM Geral', senhas: 'Senhas e acessos' };
  const BANCO = SERVICO.replace('/acesso?', '/banco?');
  // Telas que gravam ajustes de rota no Firestore.
  const GRAVA = ['painel', 'admin', 'analista'];
  // Tela -> qual senha antiga e onde fica a sessao dela, nesta aba.
  const ANTIGA = { painel: ['admin', 'painel_desbloqueado'], vendas: ['admin', 'painel_desbloqueado'],
    admin: ['admin', 'painel_desbloqueado'], analista: ['analista', 'analista_desbloqueado'] };
  const RAIZ = new URL('./', document.currentScript.src);
  // As revendas (ver revendas.py). O site de cada uma fica na sua pasta.
  const REVENDAS = [['', 'Araguaína'], ['guarai/', 'Guaraí'], ['araguatins/', 'Araguatins']];
  // O supervisor de vendas so' acompanha a propria revenda.
  const REVENDA_DO_SUPERVISOR = { 100: '', 400: '', 200: 'guarai/', 300: 'araguatins/' };
  const aqui = location.pathname.slice(RAIZ.pathname.length);
  const PASTA = (REVENDAS.find(([p]) => p && aqui.startsWith(p)) || [''])[0];
  const RECONFERIR_MS = 5 * 60000;

  const ler = chave => { try { return JSON.parse(localStorage.getItem(chave)); } catch (e) { return null; } };
  const gravar = (chave, valor) => {
    if (valor) localStorage.setItem(chave, JSON.stringify(valor)); else localStorage.removeItem(chave);
  };
  const login = () => ler('acesso_login');  // { sessao, usuario }
  const abre = qual => { const eu = login(); return !!eu && PODE[qual].includes(eu.usuario.perfil); };
  // Pasta a que o acesso esta' preso, ou null se pode escolher.
  const presoEm = () => {
    const eu = login();
    const pasta = eu && eu.usuario.perfil === 'supervisor' ? REVENDA_DO_SUPERVISOR[eu.usuario.codigo] : undefined;
    return pasta === undefined ? null : pasta;
  };
  const irParaCasa = () => {
    const preso = presoEm();
    location.href = RAIZ + (preso === null ? PASTA : preso) + CASA[login().usuario.perfil];
  };

  // Erro com .status = o servico recusou; sem .status = sem internet.
  async function pedir(corpo) {
    const eu = login();
    const r = await fetch(SERVICO, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(Object.assign({ sessao: eu && eu.sessao }, corpo)), signal: AbortSignal.timeout ? AbortSignal.timeout(12000) : undefined });
    const dados = await r.json().catch(() => ({}));
    if (dados.config) gravar('acesso_config', dados.config);
    if (r.ok) return dados;
    const erro = new Error(dados.erro || 'O serviço de senhas não respondeu.');
    if (r.status < 500) erro.status = r.status;
    throw erro;
  }

  async function conferir() {
    const eu = login();
    if (eu) {
      try {
        const { usuario } = await pedir({ acao: 'conferir' });
        gravar('acesso_login', { sessao: eu.sessao, usuario });
        return;
      } catch (err) {
        if (err.status !== 401) throw err;
        gravar('acesso_login', null);  // senha trocada, bloqueado ou vencido
      }
    }
    await pedir({ acao: 'config' });
  }

  async function sair() {
    try { await pedir({ acao: 'sair' }); } catch (err) { /* sem internet: sai so' neste aparelho */ }
    gravar('acesso_login', null);
    sessionStorage.removeItem('painel_desbloqueado');
    sessionStorage.removeItem('analista_desbloqueado');
    location.reload();
  }

  function el(tag, props, ...filhos) {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...filhos);
    return e;
  }

  document.head.append(el('style', { textContent:
    '.acesso-tela{display:flex!important;position:fixed;inset:0;z-index:100000;background:#f3f5f4;align-items:center;justify-content:center;padding:20px;overflow:auto}' +
    '.acesso-tela form{max-width:360px;width:100%;margin:auto;text-align:center;background:#fff;border:1px solid #dfe5e2;border-radius:16px;padding:28px 24px;font:16px/1.4 system-ui,sans-serif;color:#17211c}' +
    '.acesso-tela img{width:128px;height:auto;margin-bottom:14px}.acesso-tela h2{margin:0 0 4px;font-size:1.2rem}' +
    '.acesso-tela p{font-size:.9rem;color:#55625b;margin:0 0 18px}.acesso-tela label{display:block;text-align:left;font-size:.85rem;font-weight:600;margin-bottom:12px}' +
    '.acesso-tela input:not([type=checkbox]){display:block;box-sizing:border-box;width:100%;min-height:48px;margin-top:4px;padding:10px 12px;border-radius:8px;border:1px solid #c3ccc7;font:inherit;font-weight:400}' +
    '.acesso-tela label.mostrar{font-weight:400;display:flex;align-items:center;gap:8px;min-height:32px}.acesso-tela label.mostrar input{width:20px;height:20px}' +
    '.acesso-tela button{width:100%;min-height:48px;border-radius:8px;border:0;background:#0a6b41;color:#fff;font:inherit;font-weight:600;cursor:pointer}' +
    '.acesso-tela button.outro{background:none;color:#0a6b41;font-size:.9rem;margin-top:6px}.acesso-tela button:disabled{opacity:.6}' +
    '.acesso-tela .erro{color:#c81e1e;margin:12px 0 0;min-height:1.4em}' +
    '.lista-rotas li.de-outro,[hidden].acesso-revenda,#semRotaMinha[hidden]{display:none!important}' +
    '.acesso-quem{padding:12px 16px;text-align:center;font-size:.85rem;color:#55625b}.acesso-quem button{border:0;background:none;color:#0a6b41;font:inherit;font-weight:600;text-decoration:underline;min-height:44px;padding:0 8px;cursor:pointer}' }));

  let tela = null;
  function fechar() {
    if (tela) tela.remove();
    tela = null;
    document.body.classList.remove('bloqueado');
  }

  // campos: [{ nome, rotulo, senha }]; enviar(valores) devolve promessa.
  function mostrar({ titulo, texto, campos, botao, enviar, outro }) {
    if (tela) tela.remove();
    document.querySelectorAll('.bloqueio').forEach(b => b.remove());
    const entradas = campos.map(c => el('input', { name: c.nome, type: c.senha ? 'password' : 'text', required: true,
      autocomplete: c.auto || (c.senha ? 'current-password' : 'username'), autocapitalize: c.senha ? 'none' : 'characters', spellcheck: false }));
    const erro = el('p', { className: 'erro' });
    erro.setAttribute('role', 'alert');
    const btn = el('button', { type: 'submit', textContent: botao || 'Entrar' });
    const form = el('form', {},
      el('img', { src: RAIZ + 'assets/logo-og.png', width: 240, height: 166, alt: 'OG Distribuidora de Bebidas' }),
      el('h2', { textContent: titulo }), el('p', { textContent: texto }),
      ...campos.map((c, i) => el('label', {}, c.rotulo, entradas[i])));
    if (campos.some(c => c.senha)) {
      const ver = el('input', { type: 'checkbox' });
      ver.addEventListener('change', () => entradas.forEach((e, i) => {
        if (campos[i].senha) e.type = ver.checked ? 'text' : 'password';
      }));
      form.append(el('label', { className: 'mostrar' }, ver, 'Mostrar a senha'));
    }
    form.append(btn);
    if (outro) {
      const b = el('button', { type: 'button', className: 'outro', textContent: outro.texto });
      b.addEventListener('click', outro.acao);
      form.append(b);
    }
    form.append(erro);
    form.addEventListener('submit', async ev => {
      ev.preventDefault();
      btn.disabled = true;
      erro.textContent = '';
      try {
        await enviar(Object.fromEntries(entradas.map(e => [e.name, e.value])));
      } catch (err) {
        erro.textContent = err.status ? err.message : 'Sem conexão com o serviço de senhas. Confira a internet e tente de novo.';
        if (!err.status) console.error(err);
      }
      btn.disabled = false;
    });
    tela = el('div', { className: 'bloqueio acesso-tela' }, form);
    document.body.append(tela);
    if (entradas[0]) entradas[0].focus();
  }

  const recusa = texto => Object.assign(new Error(texto), { status: 400 });

  function pedirLogin(qual, pronto, texto, outro) {
    mostrar({
      titulo: TITULO[qual], outro,
      texto: texto || (qual === 'motorista' ? 'Entre com o seu código ou com a placa do caminhão.' : 'Digite o seu código e a sua senha.'),
      campos: [{ nome: 'codigo', rotulo: qual === 'motorista' ? 'Código ou placa' : 'Código' },
        { nome: 'senha', rotulo: 'Senha', senha: true }],
      enviar: async v => {
        const r = await pedir({ acao: 'entrar', codigo: v.codigo, senha: v.senha });
        gravar('acesso_login', { sessao: r.sessao, usuario: r.usuario });
        const preso = presoEm();
        if (abre(qual) && (preso === null || preso === PASTA)) { mostrarRevendas(); await pronto(); } else irParaCasa();
      },
    });
  }

  // Entrou com a senha padrao da placa: cria a do caminhao antes de seguir.
  function pedirSenhaNova(pronto) {
    mostrar({
      titulo: 'Crie a senha do caminhão', botao: 'Salvar e abrir a rota',
      texto: 'A placa vale como senha só na primeira vez. Escolha outra, com pelo menos 6 números ou letras, e passe a quem dirige este caminhão.',
      campos: [{ nome: 'senha', rotulo: 'Senha nova', senha: true, auto: 'new-password' },
        { nome: 'outra', rotulo: 'Repita a senha', senha: true, auto: 'new-password' }],
      outro: { texto: 'Sair', acao: sair },
      enviar: async v => {
        if (v.senha !== v.outra) throw recusa('As duas senhas estão diferentes.');
        const { usuario } = await pedir({ acao: 'minhaSenha', senha: v.senha });
        gravar('acesso_login', { sessao: login().sessao, usuario });
        pronto();
      },
    });
  }

  // Entrou, mas com um perfil que nao abre esta tela.
  function pedirOutro(qual, pronto) {
    pedirLogin(qual, pronto, 'O acesso ' + login().usuario.codigo + ' não abre esta tela. Entre com outro ou vá para o seu painel.',
      { texto: 'Ir para o meu painel', acao: irParaCasa });
  }

  function pedirSenhaAntiga(qual, pronto) {
    const [documento, marca] = ANTIGA[qual];
    // 'sim' e' de antes de 30/12/2026, sem sessao: pede a senha mais uma vez.
    if ((sessionStorage.getItem(marca) || 'sim') !== 'sim') return pronto();
    mostrar({
      titulo: TITULO[qual], texto: 'Digite a senha para continuar.',
      campos: [{ nome: 'senha', rotulo: 'Senha', senha: true }],
      outro: { texto: 'Entrar com código e senha', acao: () => pedirLogin(qual, pronto) },
      enviar: async v => {
        const { sessao } = await pedir({ acao: 'antiga', documento, senha: v.senha });
        sessionStorage.setItem(marca, sessao);
        await pronto();
      },
    });
  }

  // ---- barra da gestao: voltar, todas as rotas e os paineis, sempre no topo ----
  const TELAS = { painel: 'painel.html', vendas: 'vendas.html', analista: 'analista.html', admin: 'admin.html', senhas: 'senhas.html' };

  // Abre pelo codigo ou, enquanto a exigencia esta' desligada, pela senha antiga.
  const alcanca = qual => abre(qual) || !!ANTIGA[qual] && !(ler('acesso_config') || {}).gestao &&
    (sessionStorage.getItem(ANTIGA[qual][1]) || 'sim') !== 'sim';

  const ehGestao = () => Object.keys(TELAS).some(q => q !== 'vendas' && alcanca(q));
  const naListaDeRotas = /(^|\/)(index\.html)?$/.test(aqui) && !aqui.startsWith('teste-pedidos/');
  // "Todas as revendas" vale nesta aba ate' alguem escolher uma revenda.
  const TODAS = 'gestao_todas';

  document.head.append(el('style', { textContent:
    '.revenda-titulo{margin:18px 4px 10px;font-size:1.05rem}.revenda-titulo small{font-weight:400;color:#55625b}' +
    '.acesso-menu{position:sticky;top:0;z-index:1600;display:flex;gap:8px;box-sizing:border-box;min-height:60px;padding:8px 12px;background:#07502f;font:600 .95rem/1.2 system-ui,sans-serif}' +
    '.acesso-menu>*,.acesso-menu summary{box-sizing:border-box;min-height:44px}.acesso-menu>button,.acesso-menu>a,.acesso-menu summary{display:flex;align-items:center;justify-content:center;padding:0 12px;border:1px solid #7cc4a0;border-radius:8px;background:none;color:#fff;font:inherit;text-decoration:none;white-space:nowrap;cursor:pointer}' +
    '.acesso-menu>a{background:#fff;color:#07502f}.acesso-menu>button:disabled{opacity:.5;cursor:default}.acesso-menu details{position:relative;margin-left:auto}.acesso-menu summary{list-style:none}.acesso-menu summary::-webkit-details-marker{display:none}.acesso-menu summary::after{content:"\\25BE";margin-left:6px}' +
    '.acesso-menu details div{position:absolute;right:0;top:50px;width:max-content;max-width:calc(100vw - 24px);padding:6px;border-radius:10px;background:#fff;box-shadow:0 6px 24px rgba(0,0,0,.35)}.acesso-menu details a{display:flex;align-items:center;min-height:46px;padding:0 14px;border-radius:6px;color:#17211c;text-decoration:none}.acesso-menu details a[aria-current]{background:#e8f3ed;color:#07502f}' +
    '.acesso-menu :focus-visible{outline:3px solid #7cc4a0;outline-offset:2px}html.instalado .acesso-menu~header{top:60px}.acesso-menu~main .parada{scroll-margin-top:150px}' }));

  function mostrarMenu() {
    const antes = document.querySelector('.acesso-menu');
    const telas = Object.keys(TELAS).filter(alcanca);
    // Motorista e supervisor de vendas nao tem a barra.
    if (!ehGestao()) { if (antes) antes.remove(); return; }
    // A tela do motorista passa aqui de tempo em tempo: nao fecha o menu aberto.
    if (antes && antes.dataset.telas === telas.join()) return;
    if (antes) antes.remove();

    // Tudo no mesmo dia e na mesma revenda da tela aberta.
    const [, base, tela] = aqui.match(/^((?:.*\/)?)([^/]*)$/);
    const pasta = RAIZ + base.replace(/rotas\/$/, '');
    const naRota = /rotas\/$/.test(base);
    const eu = login(), minha = eu && CASA[eu.usuario.perfil];
    const casa = telas.some(q => TELAS[q] === minha) ? minha : TELAS[telas[0]];

    // Voltar: a tela anterior; aberta direto pelo link, a que fica acima desta.
    const veioDaqui = history.length > 1 && document.referrer.startsWith(RAIZ.href);
    const acima = naRota ? 'index.html' : tela === casa ? '' : casa;
    const voltar = el('button', { type: 'button', textContent: '\u2039 Voltar', disabled: !veioDaqui && !acima });
    voltar.addEventListener('click', () => { if (veioDaqui) history.back(); else location.href = pasta + acima; });

    const link = (href, texto, atual) => {
      const a = el('a', { href, textContent: texto });
      if (atual) a.setAttribute('aria-current', 'page');
      return a;
    };
    const menu = el('details', {}, el('summary', { textContent: 'Painéis' }), el('div', {}, ...telas.map(q =>
      link((q === 'senhas' ? RAIZ : pasta) + TELAS[q], TITULO[q], !naRota && tela === TELAS[q]))));
    document.addEventListener('click', ev => { if (!menu.contains(ev.target)) menu.open = false; });
    menu.addEventListener('keydown', ev => {
      if (ev.key === 'Escape') { menu.open = false; menu.firstChild.focus(); }
    });

    const todas = link(pasta + 'index.html', 'Todas as rotas', naListaDeRotas);
    todas.addEventListener('click', ev => {
      sessionStorage.setItem(TODAS, 'sim');
      if (naListaDeRotas) { ev.preventDefault(); mostrarTodas(); scrollTo(0, 0); }
    });
    const barra = el('nav', { className: 'acesso-menu' }, voltar, todas, menu);
    barra.setAttribute('aria-label', 'Menu da gestão');
    barra.dataset.telas = telas.join();
    document.body.prepend(barra);
    // As paginas de dias antigos ainda trazem os atalhos que a barra substitui.
    const atalhos = document.querySelector('.atalhos');
    if (atalhos) atalhos.remove();
    if (naListaDeRotas && sessionStorage.getItem(TODAS)) mostrarTodas();
  }

  // Na lista de rotas, junta as das outras revendas, do mesmo dia. Elas ficam
  // em listas proprias (rotas-outra): o codigo da rota pode se repetir entre
  // revendas, e a pagina aplica nas dela (lista-rotas) as trocas do seu dia.
  let todasNaTela = false;
  function mostrarTodas() {
    const seletor = document.getElementById('seletorRevenda');
    if (seletor) seletor.value = 'todas';
    if (todasNaTela) return;
    todasNaTela = true;
    const lista = document.querySelector('.lista-rotas');
    const dia = (aqui.match(/historico\/(\d{4}-\d\d-\d\d)\//) || [])[1] || document.getElementById('seletorData').value;
    const visual = [...document.styleSheets].filter(f => !f.href).flatMap(f => [...f.cssRules])
      .filter(c => (c.selectorText || '').startsWith('ul.lista-rotas')).map(c => c.cssText.replaceAll('ul.lista-rotas', 'ul.rotas-outra'));
    document.head.append(el('style', { textContent: visual.join('') }));
    let depois = false;
    REVENDAS.forEach(([pasta, nome]) => {
      const titulo = el('h2', { className: 'revenda-titulo', textContent: nome });
      if (pasta === PASTA) { lista.before(titulo); depois = true; return; }
      const outra = el('ul', { className: 'rotas-outra' });
      const situacao = el('p', { textContent: 'Carregando...' });
      if (depois) lista.parentNode.append(titulo, situacao, outra); else lista.before(titulo, situacao, outra);
      carregarOutra(pasta, dia, outra, nome).then(n => { situacao.textContent = n ? '' : 'Nenhuma rota nesta data.'; situacao.hidden = !!n; })
        .catch(err => { console.error(err); situacao.textContent = 'Não foi possível carregar as rotas de ' + nome + '. Confira a internet e recarregue a página.'; });
    });
  }

  async function carregarOutra(pasta, dia, outra, nome) {
    const endereco = RAIZ + pasta + 'historico/' + dia + '/index.html';
    const r = await fetch(endereco);
    if (r.status === 404) return 0;
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const pagina = new DOMParser().parseFromString(await r.text(), 'text/html');
    const itens = [...pagina.querySelectorAll('.lista-rotas li')];
    itens.forEach(li => {
      const a = li.querySelector('a');
      a.href = new URL(a.getAttribute('href'), endereco);
      li.dataset.revenda = nome;
    });
    outra.append(...itens);
    // Exclusoes e trocas do painel, como a propria pagina faz com as dela.
    const diaBanco = (pagina.documentElement.innerHTML.match(/where\('data', '==', '([^']+)'\)/) || [])[1];
    if (diaBanco && window.firebase) {
      firebase.firestore().collection('ajustes_rotas').where('data', '==', diaBanco).onSnapshot(achados => {
        const excluidas = new Set(), trocas = new Map();
        achados.forEach(doc => { const d = doc.data(); if (d.excluida) excluidas.add(d.pagina); else trocas.set(d.rota_id, d); });
        itens.forEach(li => {
          const troca = trocas.get(li.dataset.rota) || {}, placa = li.querySelector('.placa'), quem = li.querySelector('.quem');
          if (quem) {
            placa.dataset.original = placa.dataset.original || placa.textContent;
            quem.dataset.original = quem.dataset.original || quem.textContent;
            placa.textContent = troca.veiculo || placa.dataset.original;
            quem.textContent = troca.motorista_numero ? 'Motorista ' + troca.motorista_numero : quem.dataset.original;
          }
          li.style.display = excluidas.has(li.dataset.pagina) ? 'none' : '';
        });
      }, err => console.error('Trocas de ' + nome + ' nao carregaram:', err));
    }
    return itens.length;
  }

  function mostrarQuem() {
    mostrarMenu();
    const antes = document.querySelector('.acesso-quem');
    if (antes) antes.remove();
    const eu = login();
    if (!eu && soLivres()) {
      const entrar = el('button', { type: 'button', textContent: 'Entrar com código e senha' });
      entrar.addEventListener('click', () => {
        sessionStorage.removeItem('so_placa_livre');
        location.href = RAIZ + PASTA + 'index.html';
      });
      document.querySelector('footer').before(el('div', { className: 'acesso-quem' }, 'Placa ' + PLACA_LIVRE + ', sem senha ·', entrar));
    }
    if (!eu) return;
    const b = el('button', { type: 'button', textContent: 'Sair' });
    b.addEventListener('click', sair);
    document.querySelector('footer').before(el('div', { className: 'acesso-quem' },
      'Entrou como ' + (eu.usuario.nome ? eu.usuario.nome + ' (' + eu.usuario.codigo + ')' : eu.usuario.codigo) + ' ·', b));
  }

  // ---- escolha da revenda, nas listas de rotas e nos paineis ----
  // Leva para a mesma tela e o mesmo dia da outra revenda; se ela nao tem rota
  // naquele dia, para as rotas mais recentes dela.
  async function irParaRevenda(pasta) {
    const [, dia, tela] = aqui.slice(PASTA.length).match(/^(?:historico\/(\d{4}-\d\d-\d\d)\/)?([^/]*)$/);
    let caminho = RAIZ + pasta;
    if (dia) {
      const dias = await fetch(caminho + 'historico/manifest.json').then(r => r.json()).catch(() => []);
      if (dias.some(d => d.data === dia)) caminho += 'historico/' + dia + '/';
    }
    location.href = caminho + (tela || 'index.html');
  }

  function mostrarRevendas() {
    const antes = document.querySelector('.acesso-revenda');
    if (antes) antes.remove();
    const data = document.querySelector('.filtro-data');
    if (!data || aqui.startsWith('teste-pedidos/')) return;
    const escolha = el('select', { id: 'seletorRevenda' }, ...REVENDAS.map(([p, nome]) => new Option(nome, p, p === PASTA, p === PASTA)));
    escolha.disabled = presoEm() === PASTA;
    if (naListaDeRotas && ehGestao()) {
      escolha.prepend(new Option('Todas as revendas', 'todas'));
      if (sessionStorage.getItem(TODAS)) escolha.value = 'todas';
    }
    escolha.addEventListener('change', () => {
      if (escolha.value === 'todas') { sessionStorage.setItem(TODAS, 'sim'); return mostrarTodas(); }
      sessionStorage.removeItem(TODAS);
      irParaRevenda(escolha.value);
    });
    data.before(el('div', { className: 'filtro-data acesso-revenda' }, el('label', { htmlFor: 'seletorRevenda', textContent: 'Revenda:' }), escolha));
  }
  mostrarRevendas();
  // Voltar no navegador traz a tela com a escolha que tinha sido feita.
  addEventListener('pageshow', e => { if (e.persisted) mostrarRevendas(); });

  // ---- quem entrou como motorista ve so' a propria rota ----
  // Isto organiza a tela; as paginas das rotas continuam publicas no site.
  // O numero sai do texto da tela, que ja' acompanha a troca feita no painel.
  // As rotas desta placa abrem sem senha (pedido da empresa, 31/12/2026).
  const PLACA_LIVRE = 'OLL-3030';
  const livre = texto => texto.trim().startsWith(PLACA_LIVRE);
  const exigida = () => { const c = ler('acesso_config'); return !!c && c.motorista; };
  // Sem entrada, na lista: so' as rotas da placa livre, ate' fechar a aba.
  const soLivres = () => exigida() && !login() && sessionStorage.getItem('so_placa_livre') === 'sim';
  // texto: 'TVA-5A26 - Motorista 729', como no titulo da rota.
  const ehPlaca = codigo => /^[A-Z]{3}\d[A-Z\d]\d{2}$/.test(codigo);
  const comTraco = codigo => codigo.slice(0, 3) + '-' + codigo.slice(3);
  const comoEntrou = codigo => ehPlaca(codigo) ? 'com a placa ' + comTraco(codigo) : 'como motorista ' + codigo;
  const doMotorista = texto => {
    const eu = login();
    if (!eu || eu.usuario.perfil !== 'motorista') return true;
    if (ehPlaca(eu.usuario.codigo)) return texto.trim().startsWith(comTraco(eu.usuario.codigo));
    const numero = /Motorista (\d+)/.exec(texto);
    return !!numero && numero[1] === eu.usuario.codigo;
  };

  function prenderLista(lista) {
    const eu = login();
    const semSenha = soLivres();
    const preso = semSenha || (!!eu && eu.usuario.perfil === 'motorista');
    let minhas = 0;
    lista.querySelectorAll('li').forEach(li => {
      // So' o nome: no texto inteiro o numero emenda no de paradas.
      const nome = li.querySelector('.quem') || li.querySelector('.nome').firstChild;
      const texto = li.querySelector('.placa').textContent + ' - ' + nome.textContent;
      const minha = semSenha ? livre(texto) : doMotorista(texto);
      li.classList.toggle('de-outro', !minha);
      if (minha && li.style.display !== 'none') minhas++;
    });
    let aviso = document.getElementById('semRotaMinha');
    if (!aviso) {
      aviso = el('p', { id: 'semRotaMinha', className: 'rota-excluida' });
      lista.after(aviso);
    }
    aviso.hidden = !preso || minhas > 0;
    aviso.textContent = semSenha ? 'Nenhuma rota da placa ' + PLACA_LIVRE + ' nesta data.'
      : preso ? 'Nenhuma rota ' + (ehPlaca(eu.usuario.codigo) ? 'da placa ' + comTraco(eu.usuario.codigo) : 'do motorista ' + eu.usuario.codigo) +
        ' nesta data e revenda.' : '';
    // Sem rota aqui, a escolha da revenda fica: a dele pode ser outra.
    const revenda = document.querySelector('.acesso-revenda');
    if (revenda) revenda.hidden = preso && minhas > 0;
  }

  // Sem internet a troca de motorista vem da copia do banco no celular.
  let telaDeOutro = false;
  function prenderRota(titulo) {
    if (livre(titulo.textContent) || doMotorista(titulo.textContent)) {
      if (telaDeOutro) { telaDeOutro = false; fechar(); }
    } else if (!telaDeOutro) {
      const eu = login();
      mostrar({ titulo: 'Esta rota não é sua', campos: [], botao: 'Ver a minha rota',
        texto: 'Você entrou ' + comoEntrou(eu.usuario.codigo) + '. ' + (ehPlaca(eu.usuario.codigo)
          ? 'Se trocou de caminhão, entre com a placa dele.'
          : 'Se trocou de caminhão, peça ao controlador para mudar a rota para o seu código.'),
        enviar: async () => { location.href = RAIZ + PASTA + 'index.html'; },
        outro: { texto: 'Entrar com outro código ou placa', acao: sair } });
      telaDeOutro = true;
    }
  }

  function prender() {
    const lista = document.querySelector('.lista-rotas');
    const titulo = document.querySelector('header h1');
    if (lista) prenderLista(lista);
    else if (titulo) prenderRota(titulo);
  }

  // ---- telas do motorista: nunca prendem quem ja' entrou, mesmo sem internet ----
  function motorista() {
    let ultima = 0;
    const lista = document.querySelector('.lista-rotas');
    const alvo = lista || document.querySelector('header h1');
    const abreSemSenha = () => !login() && (lista ? soLivres() : !!alvo && livre(alvo.textContent));
    // So' em Araguaina: a placa livre nao roda nas outras revendas.
    const verLivres = PASTA ? undefined : { texto: 'Placa ' + PLACA_LIVRE + ': entrar sem senha', acao: () => {
      sessionStorage.setItem('so_placa_livre', 'sim');
      if (lista) aplicar(); else location.href = RAIZ + 'index.html';
    } };
    // style: a rota excluida no painel some da lista por ele.
    if (alvo) new MutationObserver(() => {
      // A troca de placa no painel pode abrir ou fechar a rota sem senha.
      if (!lista && exigida() && !login()) aplicar();
      else if (!tela || telaDeOutro) prender();
    })
      .observe(alvo, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['style'] });
    let criandoSenha = false;
    const aplicar = () => {
      const eu = login();
      // Sem internet nao da' para trocar: a rota abre, e pede na proxima vez.
      if (eu && eu.usuario.perfil === 'motorista' && eu.usuario.trocar && navigator.onLine) {
        if (criandoSenha) return;
        criandoSenha = true;
        telaDeOutro = false;
        pedirSenhaNova(() => { criandoSenha = false; fechar(); aplicar(); });
        return;
      }
      if (criandoSenha) { criandoSenha = false; fechar(); }
      if (exigida() && !abre('motorista') && !abreSemSenha()) {
        const pronto = () => { fechar(); aplicar(); };
        if (telaDeOutro) { telaDeOutro = false; fechar(); }
        if (!tela && login()) pedirOutro('motorista', pronto);
        else if (!tela) pedirLogin('motorista', pronto, '', verLivres);
      } else {
        if (tela && !telaDeOutro) fechar();
        prender();
      }
      mostrarQuem();
    };
    const reconferir = () => {
      if (document.hidden || Date.now() - ultima < RECONFERIR_MS) return;
      ultima = Date.now();
      conferir().catch(err => console.warn('Acesso nao conferido:', err.message)).then(aplicar);
    };
    aplicar();
    reconferir();
    document.addEventListener('visibilitychange', reconferir);
    setInterval(reconferir, RECONFERIR_MS);
  }

  // Entra no Firestore com o perfil de quem abriu a tela. So' na memoria: fechou
  // a aba, acabou. Erro com status 401 = sessao vencida.
  async function entrarNoBanco(sessao) {
    const r = await fetch(BANCO, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ sessao }) });
    if (!r.ok) throw Object.assign(new Error('HTTP ' + r.status), { status: r.status });
    const { token } = await r.json();
    if (!token) return;  // o servico ainda nao foi ligado
    if (!firebase.auth) {
      await new Promise((ok, falha) => document.head.append(el('script', { onload: ok, onerror: () => falha(new Error('sem firebase-auth')),
        src: 'https://www.gstatic.com/firebasejs/10.12.2/firebase-auth-compat.js' })));
    }
    await firebase.auth().setPersistence('none');
    await firebase.auth().signInWithCustomToken(token);
  }

  // Devolve false se a sessao venceu e e' preciso entrar de novo.
  async function liberarBanco(qual) {
    if (!GRAVA.includes(qual)) return true;
    const sessao = abre(qual) ? login().sessao : sessionStorage.getItem(ANTIGA[qual][1]);
    try {
      await Promise.race([entrarNoBanco(sessao), new Promise((ok, falha) => setTimeout(() => falha(new Error('demorou')), 12000))]);
    } catch (err) {
      console.error('Entrada no banco:', err);
      if (err.status === 401) return false;
      const aviso = el('p', { textContent: 'Tela aberta só para consulta: não foi possível liberar as alterações. Confira a internet e recarregue a página.' });
      aviso.style.cssText = 'margin:12px 16px;padding:12px;border-radius:8px;background:#fdecea;color:#8a1c1c;font-weight:600';
      aviso.setAttribute('role', 'alert');
      document.querySelector('main').prepend(aviso);
    }
    return true;
  }

  // ---- telas da gestao: a promessa so' termina com o acesso liberado ----
  function gestao(qual) {
    return new Promise(ok => {
      const pronto = async () => {
        if (!await liberarBanco(qual)) {
          if (abre(qual)) gravar('acesso_login', null); else sessionStorage.removeItem(ANTIGA[qual][1]);
          return tentar();
        }
        fechar(); mostrarQuem(); ok();
      };
      const tentar = async () => {
        await conferir();
        const eu = login();
        const preso = presoEm();
        if (abre(qual) && preso !== null && preso !== PASTA) irParaCasa();
        else if (abre(qual)) { mostrarRevendas(); await pronto(); }
        // O link antigo do painel, ja' distribuido, leva o supervisor ao dele.
        else if (eu && eu.usuario.perfil === 'supervisor' && qual === 'painel') location.replace(location.href.replace(/painel\.html.*$/, 'vendas.html'));
        else if (qual !== 'senhas' && !ler('acesso_config').gestao) await pedirSenhaAntiga(qual, pronto);
        else if (eu) pedirOutro(qual, pronto);
        else pedirLogin(qual, pronto);
      };
      tentar().catch(err => {
        console.error(err);
        mostrar({ titulo: TITULO[qual], texto: 'Sem conexão com o serviço de senhas. Confira a internet.', campos: [],
          botao: 'Tentar de novo', enviar: tentar });
      });
    });
  }

  // Ultima localizacao de cada motorista no dia, para o mapa dos paineis.
  // Chame depois de liberada a tela; avisa so' quando algo muda.
  function acompanharPosicoes(dia, aoMudar) {
    let antes = '', ultima = 0, relogio = null;
    const buscar = async () => {
      if (document.hidden || Date.now() - ultima < 55000) return;
      ultima = Date.now();
      const sessao = abre('painel') || abre('vendas') ? login().sessao : sessionStorage.getItem('painel_desbloqueado');
      try {
        const { posicoes } = await pedir({ acao: 'posicoes', dia, sessao });
        const texto = JSON.stringify(posicoes);
        if (texto === antes) return;
        antes = texto;
        aoMudar(Object.fromEntries(posicoes.map(p =>
          [p.chave, Object.assign(p, { atualizado_em: { toDate: () => new Date(p.atualizado_em_iso) }, atualizado_em_iso: p.atualizado_em })])));
      } catch (err) {
        console.warn('Localizacao dos motoristas nao respondeu:', err.message);
        if (err.status !== 401) return;
        clearInterval(relogio);  // sessao vencida: a tela pede a senha na proxima abertura
        sessionStorage.removeItem('painel_desbloqueado');
      }
    };
    relogio = setInterval(buscar, 60000);
    document.addEventListener('visibilitychange', buscar);
    buscar();
  }

  return { acompanharPosicoes, pedir, sair, mostrar, fechar, mostrarQuem, recusa,
    guardar: r => gravar('acesso_login', { sessao: r.sessao, usuario: r.usuario }),
    entrarDeNovo: (qual, texto) => new Promise(ok => pedirLogin(qual, () => { fechar(); mostrarQuem(); ok(); }, texto)),
    exigir: qual => qual === 'motorista' ? motorista() : gestao(qual) };
})();
