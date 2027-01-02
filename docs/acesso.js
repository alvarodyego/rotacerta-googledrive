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
  const INDICES = SERVICO.replace('/acesso?', '/indices?');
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
  // Cada motorista e' de uma revenda so', e os codigos nao se repetem entre elas.
  // Codigo fora daqui fica na revenda do endereco aberto.
  const MOTORISTAS = [[700, 719, 'araguatins/'], [720, 739, ''], [740, 740, 'araguatins/'], [780, 798, 'guarai/'], [799, 799, '']];
  const revendaDoMotorista = codigo => (MOTORISTAS.find(([de, ate]) => codigo >= de && codigo <= ate) || [])[2];
  const aqui = location.pathname.slice(RAIZ.pathname.length);
  const PASTA = (REVENDAS.find(([p]) => p && aqui.startsWith(p)) || [''])[0];
  const RECONFERIR_MS = 5 * 60000;
  // A casca do site, antes de a pagina chegar (porta.js).
  const naPorta = document.documentElement.hasAttribute('data-porta');

  const ler = chave => { try { return JSON.parse(localStorage.getItem(chave)); } catch (e) { return null; } };
  const gravar = (chave, valor) => {
    if (valor) localStorage.setItem(chave, JSON.stringify(valor)); else localStorage.removeItem(chave);
  };
  const login = () => ler('acesso_login');  // { sessao, usuario }
  const abre = qual => { const eu = login(); return !!eu && PODE[qual].includes(eu.usuario.perfil); };
  // Pasta a que o acesso esta' preso, ou null se pode escolher.
  const presoEm = () => {
    const eu = login();
    const { perfil, codigo } = eu ? eu.usuario : {};
    const pasta = perfil === 'supervisor' ? REVENDA_DO_SUPERVISOR[codigo] : perfil === 'motorista' ? revendaDoMotorista(codigo) : undefined;
    return pasta === undefined ? null : pasta;
  };
  const ehMotorista = () => { const eu = login(); return !!eu && eu.usuario.perfil === 'motorista'; };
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

  // Ninguem mais entrou neste aparelho: as rotas guardadas nele tambem saem (porta.js).
  const esquecer = async () => { gravar('acesso_login', null); if (window.Porta) await window.Porta.limpar(); };

  async function conferir() {
    const eu = login();
    if (eu) {
      try {
        const { usuario } = await pedir({ acao: 'conferir' });
        gravar('acesso_login', { sessao: eu.sessao, usuario });
        return;
      } catch (err) {
        if (err.status !== 401) throw err;
        await esquecer();  // senha trocada, bloqueado ou vencido
      }
    }
    await pedir({ acao: 'config' });
  }

  async function encerrar() {
    try { await pedir({ acao: 'sair' }); } catch (err) { /* sem internet: sai so' neste aparelho */ }
    await esquecer();
    sessionStorage.removeItem('painel_desbloqueado');
    sessionStorage.removeItem('analista_desbloqueado');
  }

  async function sair() {
    const eraMotorista = !!login() && login().usuario.perfil === 'motorista';
    await encerrar();
    if (!eraMotorista) return location.reload();
    // Quem saiu cai na entrada, nunca na lista de todos, mesmo com a exigencia
    // de senha desligada. Fica gravado no aparelho, para valer tambem depois.
    gravar('acesso_saiu', true);
    location.href = RAIZ + PASTA + 'index.html';
  }

  // Encerra o acesso atual e ja' pede o do proximo, que cai na tela dele.
  let trocando = false;
  async function trocarUsuario(qual) {
    trocando = true;
    await encerrar();
    sessionStorage.removeItem(TODAS);
    pedirLogin(qual, () => location.reload(), 'Digite o código e a senha de quem vai usar agora.');
  }

  function el(tag, props, ...filhos) {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...filhos);
    return e;
  }

  // O visual comum (visual.css) e, nos paineis, a arrumacao da tela (painel.js).
  // As telas do motorista ja' trazem o visual pelo app.css.
  const noPainel = !!document.getElementById('detalhesMapaGeral');
  if (!document.querySelector('link[href$="app.css"]')) document.head.append(el('link', { rel: 'stylesheet', href: RAIZ + 'visual.css' }));
  if (noPainel) {
    document.documentElement.classList.add('painel');
    document.head.append(el('script', { src: RAIZ + 'painel.js' }));
  }
  const ICONES = {
    voltar: '<path d="M15 5l-7 7 7 7"/>', abrir: '<path d="M9 5l7 7-7 7"/>', subir: '<path d="M5 15l7-7 7 7"/>', descer: '<path d="M5 9l7 7 7-7"/>',
    lista: '<path d="M8.5 6H20M8.5 12H20M8.5 18H20M4 6h.01M4 12h.01M4 18h.01"/>',
    devolucao: '<path d="M9 14.5L4 9.5l5-5"/><path d="M4 9.5h10a6 6 0 0 1 0 12h-3"/>',
    fechado: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.4 2"/>',
    pessoa: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
    grade: '<path d="M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z"/>',
    chave: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8.5-8.5M16 7l3 3"/>',
    mapa: '<path d="M9 4L3 6.5v13L9 17l6 3 6-2.5v-13L15 7 9 4zM9 4v13M15 7v13"/>',
    caminhao: '<path d="M2.5 6h11v10.5h-11zM13.5 10h4.2l3.8 3.5v3h-8z"/><circle cx="7" cy="17.5" r="2"/><circle cx="17" cy="17.5" r="2"/>',
    baixar: '<path d="M12 4v11M7 10.5l5 5 5-5M4.5 20h15"/>', mais: '<path stroke-width="3.5" d="M5 12h.01M12 12h.01M19 12h.01"/>',
    troca: '<path d="M4 8h15M15.5 4.5L19 8l-3.5 3.5M20 16H5M8.5 12.500L5 16l3.500 3.500"/>',
    sair: '<path d="M10 4H5v16h5M10 12h10M16.5 8.500L20 12l-3.500 3.500"/>',
    aviso: '<path d="M4 5h16v11.500H10L5.500 20v-3.500H4z"/>', alerta: '<path d="M12 4L2.8 20h18.4zM12 10v4.5M12 17.3h.01"/>',
    tirar: '<path d="M6 6l12 12M18 6L6 18"/>',
    entregue: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', faltam: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="3.2 3.5"/>',
    pino: '<path d="M12 21s7-6.2 7-11a7 7 0 0 0-14 0c0 4.8 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
    dinheiro: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.6"/>',
    pedido: '<path d="M6 3h9l4 4v14H6zM9.5 11h6M9.5 15h6"/>',
    caiu: '<path d="M12 5v14M6 13l6 6 6-6"/>', subiu: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  };
  const icone = qual => '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + ICONES[qual] + '</svg>';

  // O cadastro vem todo em maiusculas: "BAR DO ZE LTDA" vira "Bar do Ze Ltda".
  // So' na tela; pesquisa e mensagens seguem com o texto do cadastro.
  const MINUSCULAS = ['de', 'da', 'do', 'das', 'dos', 'e', 'em', 'na', 'no', 'com', 'para'];
  const bonito = texto => String(texto).replace(/[A-Za-zÀ-ÿ0-9]+/g, (w, i) => {
    const m = w.toLowerCase();
    if (i && MINUSCULAS.includes(m)) return m;
    if (w.length < 3 || /\d/.test(w) || !/[aeiouyà-ü]/.test(m)) return w;
    return m[0].toUpperCase() + m.slice(1);
  });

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
    '.lista-rotas li.de-outro,#semRotaMinha[hidden]{display:none!important}' +
    '.acesso-quem{padding:12px 16px;text-align:center;font-size:.85rem;color:#55625b}.acesso-quem button{border:0;background:none;color:#0a6b41;font:inherit;font-weight:600;text-decoration:underline;min-height:44px;padding:0 8px;cursor:pointer}' }));

  let tela = null;
  function fechar() {
    if (tela) tela.remove();
    tela = null;
    if (!document.body.classList.contains('bloqueado')) return;
    document.body.classList.remove('bloqueado');
    dispatchEvent(new Event('tela-liberada'));  // painel.js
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
      texto: texto || (qual === 'motorista' ? 'Entre com o seu código de motorista e a sua senha.' : 'Digite o seu código e a sua senha.'),
      campos: [{ nome: 'codigo', rotulo: qual === 'motorista' ? 'Código do motorista' : 'Código' },
        { nome: 'senha', rotulo: 'Senha', senha: true }],
      enviar: async v => {
        const r = await pedir({ acao: 'entrar', codigo: v.codigo, senha: v.senha });
        gravar('acesso_login', { sessao: r.sessao, usuario: r.usuario });
        const preso = presoEm();
        if (abre(qual) && (preso === null || preso === PASTA)) { mostrarRevendas(); await pronto(); } else irParaCasa();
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

  // ---- menu da gestao: voltar, todas as rotas e os paineis, sempre na tela ----
  // Embaixo no celular, ao lado no computador (visual.css).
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
    'html.vendo-marcadas{overflow:hidden}' +
    '.marcadas{position:fixed;inset:0;z-index:1550;overflow:auto;overscroll-behavior:contain;box-sizing:border-box;padding:16px 14px 40px;background:#f1f4f2;color:#17211c;font:400 1rem/1.45 system-ui,sans-serif}.marcadas>*{max-width:760px;margin-left:auto;margin-right:auto}' +
    '.marcadas h2{margin-top:0;margin-bottom:2px;font-size:1.25rem}.marcadas h3{margin-top:20px;margin-bottom:8px;font-size:1.05rem}.marcadas h3 small,.marcadas p{font-weight:400;color:#55625b}.marcadas p{margin-top:0;margin-bottom:8px;font-size:.9rem}' +
    '.marcadas .marcada{display:block;box-sizing:border-box;margin-bottom:8px;padding:12px 14px;border:1px solid #d9e0dc;border-left:5px solid #c81e1e;border-radius:10px;background:#fff;color:inherit;text-decoration:none;overflow-wrap:anywhere}.marcadas.fechado .marcada{border-left-color:#a16207}.marcadas .marcada b,.marcadas .marcada span{display:block}.marcadas .marcada span{margin-top:3px;font-size:.88rem;color:#55625b}.marcadas .marcada .rota{color:#17211c;font-weight:600}' +
    '.marcadas .fechar-marcadas{display:block;min-height:46px;margin-top:16px;padding:0 18px;border:1px solid #0a6b41;border-radius:8px;background:#fff;color:#07502f;font:600 1rem system-ui,sans-serif;cursor:pointer}' }));

  function mostrarMenu() {
    const antes = document.querySelector('.acesso-menu');
    const telas = Object.keys(TELAS).filter(alcanca);
    // Motorista e supervisor de vendas nao tem a barra.
    const tirar = () => {
      antes.remove();
      document.querySelectorAll('.voltar-topo, .ferramentas.na-lista').forEach(b => b.remove());
      document.documentElement.classList.remove('gestao');
    };
    if (!ehGestao()) { if (antes) tirar(); return; }
    // A tela do motorista passa aqui de tempo em tempo: nao fecha o menu aberto.
    if (antes && antes.dataset.telas === telas.join()) return;
    if (antes) tirar();

    // Tudo no mesmo dia e na mesma revenda da tela aberta.
    const [, base, tela] = aqui.match(/^((?:.*\/)?)([^/]*)$/);
    const pasta = RAIZ + base.replace(/rotas\/$/, '');
    const naRota = /rotas\/$/.test(base);
    const eu = login(), minha = eu && CASA[eu.usuario.perfil];
    const casa = telas.some(q => TELAS[q] === minha) ? minha : TELAS[telas[0]];

    // Voltar: a tela anterior; aberta direto pelo link, a que fica acima desta.
    // No celular fica no topo; no computador, no menu ao lado.
    const veioDaqui = history.length > 1 && document.referrer.startsWith(RAIZ.href);
    const acima = naRota ? 'index.html' : tela === casa ? '' : casa;
    const voltar = classe => {
      const b = el('button', { type: 'button', className: classe, disabled: !veioDaqui && !acima });
      b.innerHTML = icone('voltar') + '<span>Voltar</span>';
      b.addEventListener('click', () => { if (veioDaqui) history.back(); else location.href = pasta + acima; });
      return b;
    };

    const item = (e, desenho, curto, longo) => {
      e.innerHTML = icone(desenho) + (longo ? '<span class="curto"></span><span class="longo"></span>' : '<span></span>');
      e.children[1].textContent = curto;
      if (longo) e.children[2].textContent = longo;
      return e;
    };
    const link = (href, atual, ...resto) => {
      const a = item(el('a', { href }), ...resto);
      if (atual) a.setAttribute('aria-current', 'page');
      return a;
    };
    const PAINEIS = { painel: ['lista', 'Controlador'], vendas: ['pessoa', 'Supervisor de vendas'], analista: ['mapa', 'Analista'],
      admin: ['grade', 'ADM Geral'], senhas: ['chave', 'Senhas e acessos'] };
    const trocar = item(el('button', { type: 'button' }), 'troca', 'Trocar de usuário');
    trocar.addEventListener('click', () => {
      trocar.disabled = true;
      trocarUsuario(Object.keys(TELAS).find(q => !naRota && TELAS[q] === tela) || 'motorista');
    });
    const sairDaqui = item(el('button', { type: 'button' }), 'sair', 'Sair');
    sairDaqui.addEventListener('click', sair);
    const folha = el('div', { className: 'menu-folha', id: 'menuFolha' }, el('h3', { textContent: 'Painéis' }),
      ...telas.map(q => link((q === 'senhas' ? RAIZ : pasta) + TELAS[q], !naRota && tela === TELAS[q], ...PAINEIS[q])),
      el('div', { className: 'menu-quem' }, ...(eu ? [el('p', { textContent: eu.usuario.nome ? eu.usuario.nome + ' (' + eu.usuario.codigo + ')' : eu.usuario.codigo })] : []), trocar, sairDaqui));
    const paineis = item(el('button', { type: 'button', className: 'menu-paineis' + (!naRota && Object.values(TELAS).includes(tela) ? ' aqui' : '') }), 'grade', 'Painéis');
    paineis.setAttribute('aria-controls', folha.id);

    const todas = link(pasta + 'index.html', naListaDeRotas && !!sessionStorage.getItem(TODAS), 'lista', 'Rotas', 'Todas as rotas');
    todas.classList.add('de-todas');
    todas.addEventListener('click', ev => {
      sessionStorage.setItem(TODAS, 'sim');
      if (naListaDeRotas) {
        ev.preventDefault();
        if (marcadaNoEndereco()) { history.pushState(null, '', location.pathname); mostrarMarcadas(); }
        mostrarTodas();
        scrollTo(0, 0);
      }
    });
    // Na tela sem o banco (senhas), abrem na lista de rotas.
    const semBanco = !(window.firebase && firebase.apps.length);
    const marcadas = Object.entries(MARCADAS).map(([hash, m]) => {
      const a = link((semBanco ? pasta + 'index.html' : '') + hash, false, m.status, m.botao);
      a.className = 'so-marcadas';
      a.dataset.hash = hash;
      a.append(el('b', { className: 'conta ' + m.status }));
      return a;
    });
    // O que o motorista ve: a lista do dia, so' desta revenda. E' so' de ida: a
    // tela dele nao mostra a barra.
    const motorista = link(pasta + 'index.html', naListaDeRotas && !sessionStorage.getItem(TODAS), 'pessoa', 'Motorista', 'Tela do motorista');
    motorista.classList.add('do-motorista');
    motorista.addEventListener('click', () => sessionStorage.removeItem(TODAS));
    const marca = el('div', { className: 'menu-marca' }, el('img', { src: RAIZ + 'assets/logo-og.png', width: 240, height: 166, alt: '' }), 'Rota Certa');
    const barra = el('nav', { className: 'acesso-menu' }, marca, voltar('menu-voltar'), todas, ...marcadas, motorista, paineis, folha);
    barra.setAttribute('aria-label', 'Menu da gestão');
    barra.dataset.telas = telas.join();
    const abrirFolha = sim => { barra.classList.toggle('aberto', sim); paineis.setAttribute('aria-expanded', String(sim)); };
    abrirFolha(false);
    paineis.addEventListener('click', () => abrirFolha(!barra.classList.contains('aberto')));
    document.addEventListener('click', ev => { if (ev.target === folha || !folha.contains(ev.target) && !paineis.contains(ev.target)) abrirFolha(false); });
    barra.addEventListener('keydown', ev => { if (ev.key === 'Escape' && barra.classList.contains('aberto')) { abrirFolha(false); paineis.focus(); } });
    document.body.prepend(barra);
    document.documentElement.classList.add('gestao');
    const topo = document.querySelector('header');
    if (topo) {
      const b = voltar('no-topo voltar-topo');
      b.setAttribute('aria-label', 'Voltar');
      topo.prepend(b);
    }
    // As paginas de dias antigos ainda trazem os atalhos que a barra substitui.
    const atalhos = document.querySelector('.atalhos');
    if (atalhos) atalhos.remove();
    // A lista e' a primeira tela de quem entra pelo link principal: o mapa das
    // rotas e a posicao dos caminhoes, que ficam no painel, abrem daqui tambem
    // (pedido da empresa, 01/01/2027). Quem ja' veio do painel volta ao mesmo.
    const comMapa = [minha, TELAS.admin, TELAS.painel, TELAS.analista].find(t => telas.some(q => q !== 'vendas' && TELAS[q] === t));
    if (naListaDeRotas && comMapa) {
      const atalho = (desenho, texto, destino) => {
        const b = el('button', { type: 'button' });
        b.innerHTML = icone(desenho);
        b.append(texto);
        b.addEventListener('click', () => { location.href = destino; });
        return b;
      };
      const atalhosDoMapa = el('div', { className: 'ferramentas na-lista' }, atalho('mapa', 'Mapa das rotas', pasta + comMapa + '?ver=mapa'));
      // O painel do analista nao tem os caminhoes. A posicao e' a de agora: abre na tela de hoje.
      if (comMapa !== TELAS.analista) atalhosDoMapa.append(atalho('caminhao', 'Caminhões', RAIZ + PASTA + comMapa + '?ver=caminhoes'));
      document.querySelector('main').prepend(atalhosDoMapa);
    }
    if (naListaDeRotas && sessionStorage.getItem(TODAS)) mostrarTodas();
    if (!semBanco) { mostrarMarcadas(); setTimeout(contarMarcadas, 1500); }
  }

  // ---- so' as devolucoes, ou so' os "voltar depois", do dia da tela ----
  // Pedido da empresa (01/01/2027). Junta as tres revendas, como "Todas as
  // rotas", e acompanha as marcacoes na hora. So' le: nada e' gravado. Fica no
  // endereco (#devolucoes) para o Voltar fechar e, vindo da rota, reabrir.
  const MARCADAS = {
    '#devolucoes': { status: 'devolucao', botao: 'Devoluções', titulo: 'Devoluções', nada: 'Nenhuma devolução marcada.' },
    '#voltar-depois': { status: 'fechado', botao: 'Voltar depois', titulo: 'Voltar depois / Fechado', nada: 'Nenhum cliente para voltar depois.' },
  };
  const marcadaNoEndereco = () => MARCADAS[location.hash];
  let pararMarcadas = null;
  addEventListener('hashchange', () => mostrarMarcadas());
  addEventListener('popstate', () => mostrarMarcadas());

  function mostrarMarcadas() {
    const qual = ehGestao() ? marcadaNoEndereco() : undefined;
    const antes = document.querySelector('.marcadas');
    document.querySelectorAll('.so-marcadas').forEach(a => {
      if (qual && a.dataset.hash === location.hash) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    if (antes && qual && antes.dataset.status === qual.status) return;
    if (antes) { pararMarcadas(); antes.remove(); }
    document.documentElement.classList.toggle('vendo-marcadas', !!qual);
    if (!qual) return;

    const dia = diaDaTela();
    const fechar = el('button', { type: 'button', className: 'fechar-marcadas', textContent: 'Fechar' });
    fechar.addEventListener('click', () => { history.pushState(null, '', location.pathname + location.search); mostrarMarcadas(); });
    const tela = el('section', { className: 'marcadas ' + qual.status, tabIndex: -1 },
      el('h2', { textContent: qual.titulo }),
      el('p', { textContent: 'Rotas de ' + dia.split('-').reverse().join('/') + ', nas três revendas' }));
    tela.dataset.status = qual.status;
    tela.setAttribute('aria-label', qual.titulo);
    const paradas = [];
    pararMarcadas = () => paradas.splice(0).forEach(parar => parar());
    REVENDAS.forEach(([pasta, nome]) => {
      const conta = el('small'), lista = el('div', {}, el('p', { textContent: 'Carregando...' }));
      tela.append(el('h3', {}, nome + ' ', conta), lista);
      paradas.push(seguirMarcadas(pasta, dia, fonte => desenharMarcadas(fonte, nome, qual, conta, lista)));
    });
    tela.append(fechar);
    document.body.append(tela);
    tela.focus();
  }

  const diaDaTela = () => (aqui.match(/historico\/(\d{4}-\d\d-\d\d)\//) || [])[1] ||
    (typeof DATA_ISO === 'string' ? DATA_ISO : document.getElementById('seletorData').value);

  // O que esta' marcado em cada revenda no dia. Uma consulta so' por revenda,
  // usada pela lista e pelo numero do menu: os dois sempre batem.
  const fontes = new Map();
  function seguirMarcadas(pasta, dia, aoMudar) {
    let fonte = fontes.get(pasta);
    if (!fonte) {
      fonte = { ouvintes: new Set(), achadas: null, aviso: '' };
      fontes.set(pasta, fonte);
      fonte.avisar = () => fonte.ouvintes.forEach(f => f(fonte));
      const falhou = err => {
        console.error(err);
        fontes.delete(pasta);  // a proxima abertura tenta de novo
        fonte.aviso = 'Não foi possível carregar. Confira a internet e recarregue a página.';
        fonte.avisar();
      };
      acompanharMarcadas(pasta, dia, fonte, falhou).catch(falhou);
    }
    fonte.ouvintes.add(aoMudar);
    if (fonte.achadas || fonte.aviso) aoMudar(fonte);
    return () => fonte.ouvintes.delete(aoMudar);
  }

  const contas = new Map();  // pasta -> fonte
  function contarMarcadas() {
    REVENDAS.forEach(([pasta]) => {
      if (!contas.has(pasta)) seguirMarcadas(pasta, diaDaTela(), fonte => { contas.set(pasta, fonte); pintarContas(); });
    });
    pintarContas();
  }
  function pintarContas() {
    const achadas = [...contas.values()].flatMap(f => f.achadas || []);
    document.querySelectorAll('.so-marcadas').forEach(a => {
      const n = achadas.filter(x => x.m.status === MARCADAS[a.dataset.hash].status).length;
      a.querySelector('.conta').textContent = contas.size === REVENDAS.length && n ? n : '';
    });
  }

  async function acompanharMarcadas(pasta, dia, fonte, falhou) {
    const base = RAIZ + pasta + 'historico/' + dia + '/';
    const r = await fetch(base + 'painel.html');
    if (r.status === 404) { fonte.aviso = 'Nenhuma rota nesta data.'; fonte.avisar(); return; }
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const pagina = await r.text();
    const rotas = JSON.parse(pagina.match(/const ROTAS = (.*);\n/)[1]);
    const diaBanco = (pagina.match(/const DIA_BANCO = '([^']+)'/) || [])[1] || dia;
    fonte.base = base;

    let marcas = null, ajustes = null;
    const juntar = () => {
      if (!marcas || !ajustes) return;
      const achadas = [], codigos = new Set();
      rotas.forEach(rota => {
        rota.paradas.forEach(p => codigos.add(p.codigo).add(rota.id + '-' + p.codigo));
        // Lista de dia antigo: a exclusao ainda e' pela pagina.
        if (ajustes.has('excluida_' + (rota.exclusao || rota.pagina))) return;
        const troca = ajustes.get(rota.id) || {};
        rota.paradas.forEach(p => {
          // Cliente em duas cargas do dia e' marcado como romaneio-cliente.
          const m = marcas.get(rota.id + '-' + p.codigo) || marcas.get(p.codigo);
          if (!m || (troca.removidos || []).includes(p.codigo)) return;
          const motorista = troca.motorista_numero || rota.motorista_numero;
          achadas.push({ m, p, rota, quem: (troca.veiculo || rota.veiculo || 'Sem placa') + ' · ' + (motorista ? 'Motorista ' + motorista : 'Sem motorista definido') });
        });
      });
      // Marcacao de cliente que saiu das rotas depois de marcado: nao some calada.
      marcas.forEach((m, codigo) => {
        if (!codigos.has(codigo)) achadas.push({ m, p: { codigo, cliente: m.cliente || 'Cliente' }, quem: m.rotulo || '' });
      });
      fonte.achadas = achadas;
      fonte.avisar();
    };
    const banco = firebase.firestore();
    const ouvir = (colecao, aoChegar) => banco.collection(colecao).where('data', '==', diaBanco).onSnapshot(achados => {
      aoChegar(achados);
      juntar();
    }, falhou);
    ouvir('status_entregas', achados => { marcas = new Map(); achados.forEach(doc => marcas.set(doc.data().codigo, doc.data())); });
    ouvir('ajustes_rotas', achados => { ajustes = new Map(); achados.forEach(doc => ajustes.set(doc.data().rota_id, doc.data())); });
  }

  // O endereco do cliente so' esta' na pagina da rota.
  const enderecos = new Map();
  function enderecosDa(pagina) {
    if (!enderecos.has(pagina)) {
      enderecos.set(pagina, fetch(pagina).then(x => x.text())
        .then(x => new Map(JSON.parse(x.match(/const PARADAS = (.*);\n/)[1]).map(p => [p.codigo, p.endereco])))
        .catch(err => { console.error('Enderecos de ' + pagina + ':', err); return new Map(); }));
    }
    return enderecos.get(pagina);
  }

  function desenharMarcadas(fonte, nome, qual, conta, lista) {
    const nenhuma = texto => lista.replaceChildren(el('p', { textContent: texto }));
    if (fonte.aviso) return nenhuma(fonte.aviso);
    const achadas = fonte.achadas.filter(a => a.m.status === qual.status);
    const hora = a => a.m.atualizado_em && a.m.atualizado_em.toDate ? a.m.atualizado_em.toDate() : null;
    achadas.sort((a, b) => (hora(b) || Infinity) - (hora(a) || Infinity));
    conta.textContent = '(' + achadas.length + ')';
    if (!achadas.length) return nenhuma(qual.nada);
    lista.replaceChildren(...achadas.map(a => {
      const quando = hora(a), onde = el('span');
      const item = el(a.rota ? 'a' : 'div', { className: 'marcada' }, el('b', { textContent: a.p.codigo + ' - ' + bonito(a.p.cliente) }), onde,
        ...(pedidosENotas(a.p) ? [el('span', { textContent: pedidosENotas(a.p) })] : []),
        el('span', { className: 'rota', textContent: a.quem }),
        el('span', { textContent: (a.rota ? (/^RT/.test(a.rota.id) ? 'Rota ' : 'Romaneio ') + a.rota.id : 'Fora das rotas publicadas') + ' · ' +
          (quando ? 'Marcado em ' + quando.toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }).replace(',', ' às') : 'Marcado agora') }));
      if (a.rota) {
        const pagina = fonte.base + 'rotas/' + encodeURIComponent(a.rota.pagina) + '.html';
        item.href = pagina + '#cliente=' + encodeURIComponent(a.p.codigo);
        enderecosDa(pagina).then(e => { onde.textContent = e.get(a.p.codigo) || 'Endereço não informado'; });
      }
      return item;
    }));
  }

  // Na lista de rotas, junta as das outras revendas, do mesmo dia. Elas ficam
  // em listas proprias (rotas-outra): o codigo da rota pode se repetir entre
  // revendas, e a pagina aplica nas dela (lista-rotas) as trocas do seu dia.
  let todasNaTela = false;
  function mostrarTodas() {
    const seletor = document.getElementById('seletorRevenda');
    if (seletor) seletor.value = 'todas';
    const doMotorista = document.querySelector('.do-motorista');
    if (doMotorista) doMotorista.removeAttribute('aria-current');
    const deTodas = document.querySelector('.de-todas');
    if (deTodas) deTodas.setAttribute('aria-current', 'page');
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
        achados.forEach(doc => { const d = doc.data(); if (d.excluida) excluidas.add(d.rota_id); else trocas.set(d.rota_id, d); });
        itens.forEach(li => {
          const troca = trocas.get(li.dataset.rota) || {}, placa = li.querySelector('.placa'), quem = li.querySelector('.quem');
          if (quem) {
            placa.dataset.original = placa.dataset.original || placa.textContent;
            quem.dataset.original = quem.dataset.original || quem.textContent;
            placa.textContent = troca.veiculo || placa.dataset.original;
            quem.textContent = troca.motorista_numero ? 'Motorista ' + troca.motorista_numero : quem.dataset.original;
          }
          // Lista de dia antigo: a exclusao ainda e' pela pagina.
          li.style.display = excluidas.has('excluida_' + (li.dataset.exclusao || li.dataset.pagina)) ? 'none' : '';
        });
      }, err => console.error('Trocas de ' + nome + ' nao carregaram:', err));
    }
    return itens.length;
  }

  function mostrarQuem() {
    mostrarMenu();
    acharUltima();
    mostrarMes();
    avisarPendentes();
    const antes = document.querySelector('.acesso-quem');
    if (antes) antes.remove();
    if (ehGestao()) return;  // o menu ja' diz quem entrou e tem o Sair
    const eu = login();
    if (!eu) return;
    const b = el('button', { type: 'button', textContent: 'Sair' });
    b.addEventListener('click', sair);
    document.querySelector('footer').before(el('div', { className: 'acesso-quem' },
      'Entrou como ' + (eu.usuario.nome ? eu.usuario.nome + ' (' + eu.usuario.codigo + ')' : eu.usuario.codigo) + ' ·', b));
  }

  // ---- filtros em uma fila: revenda, data e motorista ----
  // Uma lista so' com todos os dias, no lugar de ano, mes, dia e "Ir para hoje".
  // Os campos antigos da pagina seguem nela, escondidos: outras partes os leem.
  function montarFiltros() {
    const data = document.querySelector('.filtro-data');
    if (!data || aqui.startsWith('teste-pedidos/')) return;
    const fila = el('div', { className: 'filtros' });
    data.before(fila);
    fila.append(data);
    const motorista = document.querySelector('.filtro-motorista');
    if (motorista) { fila.append(motorista); motorista.querySelector('label').textContent = 'Motorista'; }
    [...data.children].forEach(e => e.classList.add('filtro-antigo'));
    const dia = (aqui.match(/historico\/(\d{4}-\d\d-\d\d)\//) || [])[1] || document.getElementById('seletorData').value;
    const br = d => d.split('-').reverse().join('/');
    if (naListaDeRotas) return montarBusca(fila, data, dia, br);
    const escolha = el('select', { id: 'seletorDia' }, new Option(br(dia), dia, true, true));
    escolha.autocomplete = 'off';
    data.append(el('label', { htmlFor: 'seletorDia', textContent: 'Data' }), escolha);
    fetch(RAIZ + PASTA + 'historico/manifest.json').then(r => r.json()).then(dias => {
      const ordem = dias.map(d => d.data).sort().reverse();
      if (!ordem.length) return;
      if (!ordem.includes(dia)) ordem.unshift(dia);
      const meses = new Map();
      ordem.forEach(d => {
        const mes = new Date(d + 'T12:00').toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' });
        if (!meses.has(mes)) meses.set(mes, el('optgroup', { label: mes[0].toUpperCase() + mes.slice(1) }));
        meses.get(mes).append(new Option(br(d), d, d === dia, d === dia));
      });
      escolha.replaceChildren(...meses.values());
      escolha.value = dia;
      escolha.addEventListener('change', () => {
        // O dia mais novo abre a tela principal, que acompanha a rota nova.
        location.href = RAIZ + PASTA + (escolha.value === ordem[0] ? '' : 'historico/' + escolha.value + '/') + (aqui.match(/[^/]*$/)[0] || 'index.html');
      });
    }).catch(err => console.error('Lista de datas:', err));
  }

  // ---- dias em que o motorista teve rota, para a busca e para o aviso ----
  // Os dias das tres revendas, do mais novo ao mais antigo; no mesmo dia, a
  // desta tela primeiro. 'novo' e' o dia da tela principal, que acompanha a rota nova.
  let dosDias = null;
  function diasComRota() {
    if (!dosDias) {
      const pastas = [PASTA, ...REVENDAS.map(([p]) => p).filter(p => p !== PASTA)];
      dosDias = Promise.all(pastas.map(pasta => fetch(RAIZ + pasta + 'historico/manifest.json').then(r => r.ok ? r.json() : [])
        .catch(err => { if (pasta === PASTA) throw err; return []; })
        .then(l => l.map(d => d.data).sort().reverse().map((d, i) => ({ dia: d, pasta, novo: !i })))))
        .then(l => l.flat().sort((a, b) => a.dia < b.dia ? 1 : a.dia > b.dia ? -1 : 0));
      dosDias.catch(() => { dosDias = null; });
    }
    return dosDias;
  }

  // Codigo do motorista (ou a placa com que entrou), ou '' se nao da' para saber. Sem entrada, na rota aberta, vale o motorista dela.
  function quemDirige() {
    const eu = login();
    if (eu) return eu.usuario.perfil === 'motorista' ? eu.usuario.codigo : '';
    /* global motoristaAtual */
    return !ehGestao() && typeof motoristaAtual !== 'undefined' && motoristaAtual ? 'rota ' + motoristaAtual : '';
  }

  // Como na lista: vale a troca de motorista e de placa, e a rota excluida nao conta.
  const vistos = new Map();
  function minhasRotas(d) {
    const quem = quemDirige(), chave = quem + ' ' + d.pasta + d.dia;
    if (!vistos.has(chave)) {
      const daRota = quem.startsWith('rota ') && quem.slice(5);
      const minha = daRota ? texto => (/Motorista (\d+)/.exec(texto) || [])[1] === daRota : doMotorista;
      vistos.set(chave, rotasDoDia(d, minha));
      vistos.get(chave).catch(() => vistos.delete(chave));
    }
    return vistos.get(chave);
  }
  // O banco so' e' ligado no fim da pagina.
  const paginaPronta = new Promise(ok => document.readyState === 'loading' ? addEventListener('DOMContentLoaded', ok) : ok());
  async function rotasDoDia(d, minha) {
    await paginaPronta;
    const endereco = RAIZ + d.pasta + 'historico/' + d.dia + '/index.html';
    const r = await fetch(endereco);
    if (r.status === 404) return [];
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const pagina = new DOMParser().parseFromString(await r.text(), 'text/html');
    const diaBanco = (pagina.documentElement.innerHTML.match(/where\('data', '==', '([^']+)'\)/) || [])[1];
    const excluidas = new Set(), trocas = new Map();
    // Sem resposta do banco, a busca usa a rota como saiu; o aviso nao cobra.
    let conferida = true;
    const ajustes = await doBanco('ajustes_rotas', diaBanco).catch(() => { conferida = false; return []; });
    if (ajustes.daCopia) conferida = false;
    ajustes.forEach(a => { if (a.excluida) excluidas.add(a.rota_id); else trocas.set(a.rota_id, a); });
    return [...pagina.querySelectorAll('.lista-rotas li')].flatMap(li => {
      const troca = trocas.get(li.dataset.rota) || {}, nome = li.querySelector('.quem') || li.querySelector('.nome').firstChild;
      const placa = troca.veiculo || li.querySelector('.placa').textContent;
      if (excluidas.has('excluida_' + (li.dataset.exclusao || li.dataset.pagina)) ||
          !minha(placa + ' - ' + (troca.motorista_numero ? 'Motorista ' + troca.motorista_numero : nome.textContent))) return [];
      return [{ dia: d.dia, diaBanco, conferida, placa, removidos: troca.removidos || [], rota: li.dataset.rota, km: parseFloat((/([\d.]+) km/.exec(li.textContent) || [])[1]) || 0, paradas: (/\d+ paradas?/.exec((li.querySelector('small') || li).textContent) || [''])[0],
        endereco: new URL(li.querySelector('a').getAttribute('href'), endereco).href }];
    });
  }
  async function doBanco(colecao, diaBanco) {
    if (!diaBanco || !(window.firebase && firebase.apps.length)) throw new Error('sem banco');
    return lerBanco(firebase.firestore().collection(colecao).where('data', '==', diaBanco));
  }
  // .daCopia: sem internet o banco responde com o que tem no celular, que pode
  // estar incompleto.
  async function lerBanco(busca) {
    const achados = await Promise.race([busca.get(),
      new Promise((ok, falha) => setTimeout(() => falha(new Error('demorou')), 6000))]);
    const l = [];
    achados.forEach(doc => l.push(doc.data()));
    l.daCopia = achados.metadata.fromCache;
    return l;
  }

  // ---- numeros do mes do motorista, na lista de rotas ----
  // Pedido da empresa, 01/01/2027. Um dia e' lido do banco uma vez: com todas as
  // paradas marcadas vale ate' amanha (o controlador pode reabrir a rota), e
  // depois de 16 dias para sempre, porque o banco nao aceita mais mudanca.
  async function numerosDoDia(d) {
    const chave = quemDirige() + ' ' + d.pasta + d.dia, hoje = diaLocal(0), guardado = (ler('acesso_mes_2') || {})[chave];
    if (guardado && (guardado.fixo || guardado.em === hoje)) return guardado.n;
    const n = { entregue: 0, devolucao: 0, fechado: 0, total: 0, rotas: 0, km: 0 };
    let completo = true;
    const rotas = await minhasRotas(d);
    for (const r of rotas) {
      if (!r.conferida) throw new Error('sem as trocas do painel');
      const resposta = await fetch(r.endereco);
      if (resposta.status === 404) continue;
      if (!resposta.ok) throw new Error('HTTP ' + resposta.status);
      const paradas = JSON.parse((await resposta.text()).match(/const PARADAS = (.*);\n/)[1]).filter(p => !r.removidos.includes(p.codigo));
      const marcas = await marcasDe(r.diaBanco, paradas.flatMap(p => p.chave ? [p.chave, p.codigo] : [p.codigo]));
      let feitas = 0;
      paradas.forEach(p => {
        const marca = marcas.get(p.chave) || marcas.get(p.codigo);
        if (!marca) return;
        feitas++;
        if (marca in n) n[marca]++;
      });
      n.total += paradas.length;
      if (feitas) { n.rotas++; n.km += r.km; }
      if (feitas < paradas.length) completo = false;
    }
    const fixo = d.dia < diaLocal(17);
    if (fixo || (completo && d.dia < hoje)) gravar('acesso_mes_2', Object.assign(ler('acesso_mes_2') || {}, { [chave]: fixo ? { n, fixo } : { n, em: hoje } }));
    return n;
  }
  // Os dois indices de devolucao do mes (indice_devolucao.py). Vem com a sessao:
  // cada um recebe apenas os proprios.
  async function indicesDoMes(mes) {
    const r = await fetch(INDICES, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ sessao: login().sessao, mes }) });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const n = await r.json(), duas = v => Math.round(v * 100) / 100;
    return { faturamento: n.devolucao === null ? null : duas(n.devolucao), pedidos: n.pedidos ? duas(100 * n.devolvidos / n.pedidos) : null,
      conta: n.pedidos ? numero(n.devolvidos) + ' de ' + numero(n.pedidos) + ' pedidos com devolução' : '' };
  }
  const numero = n => n.toLocaleString('pt-BR', { maximumFractionDigits: 0 });
  const porcento = v => v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + '%';
  // So' as marcacoes destes clientes, e nao as do dia inteiro: o banco cobra por leitura.
  async function marcasDe(diaBanco, codigos) {
    const marcas = new Map(), partes = [];
    for (let i = 0; i < codigos.length; i += 30) partes.push(codigos.slice(i, i + 30));
    (await Promise.all(partes.map(parte => lerBanco(firebase.firestore().collection('status_entregas')
      .where(firebase.firestore.FieldPath.documentId(), 'in', parte.map(c => diaBanco + '_' + c)))))).forEach(l => {
      if (l.daCopia) throw new Error('sem internet');
      l.forEach(m => marcas.set(m.codigo, m.status));
    });
    return marcas;
  }

  // ---- desenhos dos numeros do motorista (modelo aprovado pela empresa em 01/01/2027) ----
  // Meta de devolucao dada pela empresa: ate' 2%. Amarelo ate' 3%, vermelho acima.
  const META = 2, ATENCAO = 3, FUNDO_DE_ESCALA = 6;
  const quadro = (classe, html) => { const c = el('section', { className: 'quadro ' + classe }); c.innerHTML = html; return c; };
  const cabecalho = (nome, quando) => '<div class="titulo"><h2>' + nome + '</h2><span>' + quando + '</span></div>';
  // So' entram numeros e textos fixos: nada do cadastro vai para o innerHTML.
  function andamentoDaRota(n) {
    const volta = 2 * Math.PI * 46, feitas = n.entregue + n.devolucao + n.fechado;
    let inicio = 0;
    const arcos = ['entregue', 'devolucao', 'fechado'].filter(q => n[q]).map(q => {
      const tam = volta * n[q] / n.total, arco = '<circle class="' + q + '" cx="56" cy="56" r="46" stroke-dasharray="' + (feitas === n[q] ? tam : Math.max(tam - 2, 1)) + ' ' + volta + '" stroke-dashoffset="' + -inicio + '"/>';
      inicio += tam;
      return arco;
    }).join('');
    return quadro('andamento-rota', '<div class="anel"><svg viewBox="0 0 112 112" aria-hidden="true"><circle cx="56" cy="56" r="46"/>' + arcos + '</svg><p><b>' + feitas + '</b>de ' + n.total + '</p></div><ul>' +
      [['entregue', 'Entregues', n.entregue], ['devolucao', 'Devolvidos', n.devolucao], ['fechado', 'Para voltar', n.fechado], ['faltam', 'Faltam', n.total - feitas]]
        .map(([q, nome, v]) => '<li class="' + q + '">' + icone(q) + nome + '<b>' + v + '</b></li>').join('') + '</ul>');
  }
  function entregasDoMes(dias) {
    const soma = k => dias.reduce((t, d) => t + d[k], 0), maior = Math.max(1, ...dias.map(d => d.entregue)), rotas = soma('rotas');
    if (!rotas) return quadro('entregas', '<h3>Clientes entregues</h3><p>Nenhuma entrega marcada neste mês.</p>');
    // Mes cheio nao cabe com todos os numeros: fica o maior, e o toque mostra os outros.
    const cheio = dias.length > 12, oMaior = dias.findIndex(d => d.entregue === maior);
    const media = 'média de ' + numero(soma('entregue') / rotas) + ' por rota';
    const c = quadro('entregas' + (cheio ? ' cheio' : ''), '<h3>Clientes entregues</h3><p class="destaque"><b>' + numero(soma('entregue')) + '</b><span>' + media + '</span></p><div class="barras">' +
      dias.map((d, i) => '<button type="button" aria-label="Dia ' + +d.dia.slice(8) + ': ' + d.entregue + ' clientes entregues">' +
        '<b>' + (!cheio || i === oMaior ? d.entregue : '') + '</b><i style="height:' + Math.round(84 * d.entregue / maior) + 'px"></i>' +
        '<span>' + (!cheio || (dias.length - 1 - i) % 2 === 0 ? d.dia.slice(8) : '') + '</span></button>').join('') + '</div><dl>' +
      [['caminhao', rotas, rotas === 1 ? 'Rota feita' : 'Rotas feitas'], ['pino', numero(soma('km')) + ' km', 'Distância das rotas'], ['fechado', soma('fechado'), 'Clientes para voltar']]
        .map(([q, v, nome]) => '<div>' + icone(q) + '<dt>' + nome + '</dt><dd>' + v + '</dd></div>').join('') + '</dl>');
    const legenda = c.querySelector('.destaque span');
    c.querySelectorAll('.barras button').forEach((b, i) => b.addEventListener('click', () => {
      const ligar = !b.classList.contains('escolhido');
      c.querySelectorAll('.escolhido').forEach(x => x.classList.remove('escolhido'));
      b.classList.toggle('escolhido', ligar);
      legenda.textContent = ligar ? 'dia ' + +dias[i].dia.slice(8) + ': ' + dias[i].entregue : media;
    }));
    return c;
  }
  function devolucaoDoMes(v, antes, mesAntes) {
    const ponto = (x, raio) => { const a = Math.PI * (1 - Math.min(Math.max(x, 0), FUNDO_DE_ESCALA) / FUNDO_DE_ESCALA); return (60 + raio * Math.cos(a)).toFixed(2) + ' ' + (60 - raio * Math.sin(a)).toFixed(2); };
    const arco = (de, ate, classe) => '<path class="' + classe + '" d="M' + ponto(de, 50) + 'A50 50 0 0 1 ' + ponto(ate, 50) + '"/>';
    const medidor = (nome, desenho, qual, nota) => {
      const valor = v[qual], anterior = antes && antes[qual];
      const [classe, sinal, situacao] = valor === null ? ['', '', ''] : valor <= META ? ['bom', 'entregue', 'Na meta'] : valor <= ATENCAO ? ['medio', 'alerta', 'Atenção'] : ['ruim', 'alerta', 'Acima da meta'];
      return '<div><h4>' + icone(desenho) + nome + '</h4><svg viewBox="0 0 120 68" aria-hidden="true"><g>' + arco(0, META - .04, 'bom') + arco(META + .04, ATENCAO - .04, 'medio') + arco(ATENCAO + .04, FUNDO_DE_ESCALA, 'ruim') + '</g>' +
        (valor === null ? '' : '<path class="ponteiro" d="M' + ponto(valor, 37) + 'L60 60"/><circle cx="60" cy="60" r="4.5"/>') + '</svg><strong>' + (valor === null ? '–' : porcento(valor)) + '</strong>' +
        (valor === null ? '<p>Sem dados neste mês</p>' : '<em class="' + classe + '">' + icone(sinal) + situacao + '</em><p>' + nota + '</p>') +
        (valor === null || anterior === null || anterior === undefined ? '' : '<p class="antes">' + (valor === anterior ? '' : icone(valor < anterior ? 'caiu' : 'subiu')) + '<span>' + (valor === anterior ? 'Igual' : valor < anterior ? 'Melhorou' : 'Piorou') + '<br>' + mesAntes + ': ' + porcento(anterior) + '</span></p>') + '</div>';
    };
    return quadro('devolucao-mes', '<header><h3>Devolução</h3><span>Meta: até ' + META + '%</span></header><div class="medidores">' +
      medidor('Faturamento', 'dinheiro', 'faturamento', 'do valor das cargas voltou') + medidor('Pedidos', 'pedido', 'pedidos', v.conta) + '</div>');
  }

  // ---- rota de dia anterior que o motorista esqueceu de finalizar ----
  // Pedido da empresa, 01/01/2027. Conta a partir desta data: as de dezembro
  // eram teste e nunca foram finalizadas. Depois de 16 dias o banco nao aceita
  // mais a finalizacao (firestore.rules), entao nao adianta cobrar.
  const COBRA_DESDE = '2027-01-01', COBRA_DIAS = 15;
  const diaLocal = menos => { const d = new Date(Date.now() - menos * 864e5); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-'); };
  let cobrancas = 0;
  async function avisarPendentes() {
    const naRota = /(^|\/)rotas\//.test(aqui), vez = ++cobrancas;
    if (naPorta || !naListaDeRotas && !naRota) return;
    const tirar = () => { const antes = document.querySelector('.falta-finalizar'); if (antes) antes.remove(); };
    if (!quemDirige()) return tirar();
    try {
      const hoje = diaLocal(0), limite = diaLocal(COBRA_DIAS);
      const dias = (await diasComRota()).filter(d => d.dia < hoje && d.dia >= COBRA_DESDE && d.dia >= limite);
      const rotas = (await Promise.all(dias.map(minhasRotas))).flat();
      if (rotas.some(r => !r.conferida)) throw new Error('sem as trocas do painel');
      const fins = new Map(await Promise.all([...new Set(rotas.map(r => r.diaBanco))].map(async dia => {
        const l = await doBanco('rotas_finalizadas', dia);
        if (l.daCopia) throw new Error('sem internet');
        return [dia, new Set(l.filter(f => !f.reaberta_em && Date.parse(f.marcada_em)).map(f => f.rota))];
      })));
      const daqui = decodeURIComponent(aqui.replace(/^.*\/rotas\//, 'rotas/'));
      const diaDaqui = typeof DATA_ISO !== 'undefined' ? DATA_ISO : '';
      const faltam = rotas.filter(r => !fins.get(r.diaBanco).has(r.rota) &&
        !(naRota && r.dia === diaDaqui && decodeURIComponent(r.endereco).endsWith(daqui))).sort((a, b) => a.dia < b.dia ? -1 : 1);
      if (vez !== cobrancas) return;
      tirar();
      if (!faltam.length) return;
      const caixa = el('section', { className: 'falta-finalizar' },
        el('h2', { textContent: 'Falta finalizar ' + faltam.length + (faltam.length === 1 ? ' rota' : ' rotas') }),
        ...faltam.map(r => {
          const a = el('a', { href: r.endereco }, el('b', { textContent: r.dia.split('-').reverse().join('/') }),
            el('span', { textContent: 'Rota ' + r.placa + (r.paradas ? ', ' + r.paradas : '') }));
          a.insertAdjacentHTML('beforeend', icone('abrir'));
          return a;
        }));
      caixa.setAttribute('role', 'status');
      // Na rota, abaixo da proxima parada: nao empurra os botoes de marcar na hora do toque.
      const abas = naRota && document.querySelector('.abas');
      if (abas) abas.before(caixa);
      else if (naRota) document.querySelector('header').after(caixa);
      else (document.querySelector('.dias-do-mes') || document.querySelector('.filtros')).after(caixa);
    } catch (err) { console.warn('Rotas sem finalizar:', err.message); }  // sem certeza, nao cobra
  }
  addEventListener('pageshow', e => { if (e.persisted) avisarPendentes(); });
  addEventListener('online', avisarPendentes);
  // Espera a pagina da rota receber a troca de motorista feita no painel.
  addEventListener('load', () => setTimeout(avisarPendentes, 1500));

  // Na lista de rotas (pedido da empresa, 01/01/2027): um botao com a ultima
  // data em que a pessoa teve rota, e o mes, que mostra os dias dela. Quem nao
  // entrou como motorista ve todos os dias com rota.
  let acharUltima = () => {}, mostrarMes = () => {};
  function montarBusca(fila, data, dia, br) {
    const umDia = /historico\//.test(aqui);
    const botao = el('button', { type: 'button', id: 'ultimaRota', textContent: '...', disabled: true });
    const mes = el('select', { id: 'seletorMesRota' }, new Option('Escolher', '', true, true));
    mes.autocomplete = 'off';
    const dias = el('div', { className: 'dias-do-mes', hidden: true });
    dias.setAttribute('role', 'status');
    data.append(el('label', { htmlFor: 'ultimaRota', textContent: 'Última rota' }), botao);
    data.before(el('div', { className: 'filtro-mes' }, el('label', { htmlFor: 'seletorMesRota', textContent: 'Mês' }), mes));
    fila.classList.add('por-mes');
    fila.after(dias);
    const titulo = document.querySelector('header h1');
    if (titulo && dia && !umDia) titulo.textContent = 'Rotas de ' + br(dia);

    const ir = d => RAIZ + d.pasta + (d.novo ? '' : 'historico/' + d.dia + '/') + 'index.html';
    const teveRota = d => quemDirige() ? minhasRotas(d).then(l => l.length > 0) : Promise.resolve(d.pasta === PASTA);

    let procurado = null;
    acharUltima = async () => {
      const quem = quemDirige();
      if (procurado === quem) return;
      procurado = quem;
      mes.value = ''; dias.hidden = true;
      botao.disabled = true; botao.textContent = 'Procurando';
      let achou = null, falhou = false;
      try {
        // Ate' 60 dias de rota para tras, de cinco em cinco: quase sempre acha no comeco.
        const lista = (await diasComRota()).slice(0, 60);
        for (let i = 0; i < lista.length && !achou && procurado === quem; i += 5) {
          const grupo = lista.slice(i, i + 5);
          const tem = await Promise.all(grupo.map(teveRota));
          achou = grupo[tem.indexOf(true)];
        }
      } catch (err) { console.error('Ultima rota:', err); falhou = true; }
      if (procurado !== quem) return;  // entrou outra pessoa enquanto procurava
      if (falhou) procurado = null;
      botao.textContent = achou ? br(achou.dia) : falhou ? 'Sem conexão' : 'Nenhuma';
      botao.disabled = !achou;
      botao.onclick = () => { location.href = ir(achou); };
      if (achou && achou.dia === dia && achou.pasta === PASTA) botao.setAttribute('aria-current', 'date'); else botao.removeAttribute('aria-current');
    };
    paginaPronta.then(() => acharUltima());
    addEventListener('online', () => acharUltima());

    const nomeDoMes = m => { const n = new Date(m + '-15T12:00').toLocaleDateString('pt-BR', { month: 'short' }).replace('.', ''); return n[0].toUpperCase() + n.slice(1) + '/' + m.slice(0, 4); };
    diasComRota().then(l => mes.append(...[...new Set(l.map(d => d.dia.slice(0, 7)))].map(m => new Option(nomeDoMes(m), m))))
      .catch(err => console.error('Lista de datas:', err));

    let vezDoMes = 0;
    mostrarMes = async () => {
      const vez = ++vezDoMes, eu = login(), m = mes.value || (dia || diaLocal(0)).slice(0, 7);
      const antes = document.querySelector('.meu-mes');
      // So' para quem entrou com o proprio codigo (pedido da empresa); pela placa nao da' para saber quem e'.
      if (!eu || eu.usuario.perfil !== 'motorista' || ehPlaca(eu.usuario.codigo)) { if (antes) antes.remove(); return; }
      const porExtenso = (qual, como) => { const n = new Date(qual + '-15T12:00').toLocaleDateString('pt-BR', como); return n[0].toUpperCase() + n.slice(1); };
      const mesAntes = new Date(new Date(m + '-15T12:00').getTime() - 30 * 864e5).toISOString().slice(0, 7);
      const aviso = texto => quadro('', '<p>' + texto + '</p>');
      const rota = el('div', { hidden: true }), caixa = el('section', { className: 'meu-mes' }, rota);
      caixa.insertAdjacentHTML('beforeend', cabecalho('Meu mês', porExtenso(m, { month: 'long', year: 'numeric' })));
      let entregas = aviso('Somando as entregas...'), devolucao = aviso('Buscando a devolução...');
      caixa.append(entregas, devolucao);
      if (antes) antes.replaceWith(caixa); else document.querySelector('main').append(caixa);
      // O mes anterior e' so' a comparacao: sem ele, o medidor aparece do mesmo jeito.
      Promise.all([indicesDoMes(m), indicesDoMes(mesAntes).catch(() => null)])
        .then(([v, a]) => devolucaoDoMes(v, a, porExtenso(mesAntes, { month: 'long' })))
        .catch(err => { console.warn('Indices de devolucao:', err.message); return aviso('A devolução aparece quando houver internet.'); })
        .then(novo => devolucao.replaceWith(novo));
      try {
        const todos = await diasComRota(), lidos = new Map();
        const numeros = d => { const c = d.pasta + d.dia; if (!lidos.has(c)) lidos.set(c, numerosDoDia(d)); return lidos.get(c); };
        const juntar = l => l.reduce((t, n) => { Object.keys(t).forEach(k => { t[k] += n[k]; }); return t; }, { entregue: 0, devolucao: 0, fechado: 0, total: 0, rotas: 0, km: 0 });
        // A rota do dia aberto na tela, somada se ele tiver duas cargas.
        Promise.all(todos.filter(d => d.dia === dia).map(numeros)).then(l => {
          const n = juntar(l);
          if (!n.total) return;
          rota.innerHTML = cabecalho('Minha rota', br(dia));
          rota.append(andamentoDaRota(n));
          rota.hidden = false;
        }).catch(err => console.warn('Andamento da rota:', err.message));
        const lista = todos.filter(d => d.dia.startsWith(m) && d.dia <= diaLocal(0)), porDia = new Map();
        for (let i = 0; i < lista.length; i += 6) {
          const grupo = lista.slice(i, i + 6), achados = await Promise.all(grupo.map(numeros));
          if (vez !== vezDoMes) return;
          achados.forEach((n, j) => { const d = grupo[j].dia; porDia.set(d, [...(porDia.get(d) || []), n]); });
        }
        const dias = [...porDia].map(([d, l]) => ({ dia: d, ...juntar(l) })).filter(d => d.rotas).sort((a, b) => a.dia < b.dia ? -1 : 1);
        entregas.replaceWith(entregas = entregasDoMes(dias));
      } catch (err) {
        console.warn('Numeros do mes:', err.message);
        if (vez === vezDoMes) entregas.replaceWith(entregas = aviso('As entregas aparecem quando houver internet.'));
      }
    };
    paginaPronta.then(() => mostrarMes());
    addEventListener('online', () => mostrarMes());
    addEventListener('pageshow', e => { if (e.persisted) mostrarMes(); });

    mes.addEventListener('change', async () => {
      const m = mes.value;
      mostrarMes();
      dias.hidden = !m;
      if (!m) return;
      dias.textContent = 'Procurando...';
      let texto = '', achados = [];
      try {
        const lista = (await diasComRota()).filter(d => d.dia.startsWith(m));
        const tem = await Promise.all(lista.map(teveRota));
        achados = lista.filter((d, i) => tem[i]);
        if (!achados.length) texto = 'Nenhuma rota em ' + nomeDoMes(m) + '.';
      } catch (err) { console.error('Dias do mes:', err); texto = 'Não foi possível buscar as datas. Confira a internet e escolha o mês de novo.'; }
      if (mes.value !== m) return;
      if (texto) { dias.textContent = texto; mes.value = ''; return; }
      dias.replaceChildren(...achados.map(d => {
        const outra = d.pasta !== PASTA && REVENDAS.find(([p]) => p === d.pasta)[1];
        const a = el('a', { href: ir(d) }, el('b', { textContent: d.dia.slice(8) }),
          outra || new Date(d.dia + 'T12:00').toLocaleDateString('pt-BR', { weekday: 'short' }).replace('.', ''));
        a.setAttribute('aria-label', br(d.dia) + (outra ? ', ' + outra : ''));
        if (d.dia === dia && d.pasta === PASTA) a.setAttribute('aria-current', 'date');
        return a;
      }));
    });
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
    // O motorista nao escolhe: o codigo dele ja' diz a revenda (pedido da empresa, 01/01/2027).
    if (ehMotorista()) return;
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
    data.before(el('div', { className: 'filtro-data acesso-revenda' }, el('label', { htmlFor: 'seletorRevenda', textContent: 'Revenda' }), escolha));
  }
  montarFiltros();
  mostrarRevendas();
  // Voltar no navegador traz a tela com a escolha que tinha sido feita.
  addEventListener('pageshow', e => { if (e.persisted) mostrarRevendas(); });

  // ---- quem entrou como motorista ve so' a propria rota ----
  // O servico (supabase/rotas) ja' entrega so' as dele; isto acompanha a troca
  // feita no painel com a tela aberta e vale para a copia guardada no celular.
  // O numero sai do texto da tela, que ja' acompanha a troca feita no painel.
  // Codigo que abre todas as rotas de uma placa, seja qual for o motorista
  // delas (pedido da empresa, 01/01/2027).
  const PLACA_DO_CODIGO = { 799: 'OLL-3030' };
  const exigida = () => { const c = ler('acesso_config'); return (!!c && c.motorista) || (!login() && ler('acesso_saiu') === true); };
  // texto: 'TVA-5A26 - Motorista 729', como no titulo da rota.
  const ehPlaca = codigo => /^[A-Z]{3}\d[A-Z\d]\d{2}$/.test(codigo);
  const comTraco = codigo => codigo.slice(0, 3) + '-' + codigo.slice(3);
  const comoEntrou = codigo => ehPlaca(codigo) ? 'com a placa ' + comTraco(codigo) : 'como motorista ' + codigo;
  const doMotorista = texto => {
    const eu = login();
    if (!eu || eu.usuario.perfil !== 'motorista') return true;
    if (ehPlaca(eu.usuario.codigo)) return texto.trim().startsWith(comTraco(eu.usuario.codigo));
    const placa = PLACA_DO_CODIGO[eu.usuario.codigo];
    if (placa && texto.trim().startsWith(placa)) return true;
    const numero = /Motorista (\d+)/.exec(texto);
    return !!numero && numero[1] === eu.usuario.codigo;
  };

  function prenderLista(lista) {
    const eu = login();
    const preso = !!eu && eu.usuario.perfil === 'motorista';
    let minhas = 0;
    lista.querySelectorAll('li').forEach(li => {
      // So' o nome: no texto inteiro o numero emenda no de paradas.
      const nome = li.querySelector('.quem') || li.querySelector('.nome').firstChild;
      const minha = doMotorista(li.querySelector('.placa').textContent + ' - ' + nome.textContent);
      li.classList.toggle('de-outro', !minha);
      if (minha && li.style.display !== 'none') minhas++;
    });
    let aviso = document.getElementById('semRotaMinha');
    if (!aviso) {
      aviso = el('p', { id: 'semRotaMinha', className: 'rota-excluida' });
      lista.after(aviso);
    }
    aviso.hidden = !preso || minhas > 0;
    aviso.textContent = preso ? 'Nenhuma rota ' + (ehPlaca(eu.usuario.codigo) ? 'da placa ' + comTraco(eu.usuario.codigo) : 'do motorista ' + eu.usuario.codigo) +
        ' nesta data.' : '';
    // Na lista de outra revenda so' fica quem tem rota nela (ajuda entre as unidades).
    const casa = presoEm();
    if (preso && !minhas && casa !== null && casa !== PASTA) irParaCasa();
  }

  // Sem internet a troca de motorista vem da copia do banco no celular.
  let telaDeOutro = false;
  function prenderRota(titulo) {
    if (doMotorista(titulo.textContent)) {
      if (telaDeOutro) { telaDeOutro = false; fechar(); }
    } else if (!telaDeOutro) {
      rotaDeOutro();
      telaDeOutro = true;
    }
  }
  function rotaDeOutro() {
    const eu = login();
    mostrar({ titulo: 'Esta rota não é sua', campos: [], botao: 'Ver a minha rota',
      texto: 'Você entrou ' + comoEntrou(eu.usuario.codigo) + '. ' + (ehPlaca(eu.usuario.codigo)
        ? 'Se trocou de caminhão, entre com a placa dele.'
        : 'Se trocou de caminhão, peça ao controlador para mudar a rota para o seu código.'),
      enviar: async () => irParaCasa(),
      outro: { texto: 'Entrar com outro código', acao: sair } });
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
    const alvo = document.querySelector('.lista-rotas') || document.querySelector('header h1');
    // style: a rota excluida no painel some da lista por ele.
    if (alvo) new MutationObserver(() => { if (!tela || telaDeOutro) prender(); })
      .observe(alvo, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['style'] });
    const aplicar = () => {
      if (trocando) return;
      if (exigida() && !abre('motorista')) {
        // A tela aberta era de outra pessoa: busca de novo, ja' com esta entrada.
        const pronto = () => location.reload();
        if (telaDeOutro) { telaDeOutro = false; fechar(); }
        if (!tela && login()) pedirOutro('motorista', pronto);
        else if (!tela) pedirLogin('motorista', pronto);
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
        if (naPorta) { fechar(); return ok(); }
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

  // ---- na porta do site, antes de a pagina chegar (porta.js) ----
  // Cada uma termina quando da' para pedir a pagina de novo.
  const avisar = tela => new Promise(ok => mostrar(Object.assign({ campos: [], enviar: async () => { fechar(); ok(); } }, tela)));
  const pedirNaPorta = (como, qual, texto) => new Promise(ok => como(qual, () => { fechar(); ok(); }, texto));
  async function entrada(qual) {
    if (qual !== 'motorista') return gestao(qual);
    while (!login() && !ler('acesso_config')) {
      try { await conferir(); } catch (err) {
        await avisar({ titulo: TITULO[qual], texto: 'Sem conexão com o serviço de senhas. Confira a internet.', botao: 'Tentar de novo' });
      }
    }
    if (exigida() && !abre(qual)) await outroAcesso(qual);
    // O atalho do celular e o link antigo abrem Araguaina: leva cada motorista a' revenda dele.
    // Quem veio de outra tela do site ("Ultima rota") escolheu este endereco.
    const casa = presoEm();
    if (ehMotorista() && casa !== null && casa !== PASTA && /^(index\.html)?$/.test(aqui.slice(PASTA.length)) &&
        !document.referrer.startsWith(RAIZ.href)) {
      irParaCasa();
      await new Promise(() => {});
    }
  }
  const outroAcesso = qual => pedirNaPorta(login() ? pedirOutro : pedirLogin, qual);
  // O servico nao aceitou mais a entrada que estava no aparelho.
  async function venceu(qual) {
    const tinha = !!login();
    await esquecer();
    Object.values(ANTIGA).forEach(([, marca]) => sessionStorage.removeItem(marca));
    await conferir().catch(err => console.warn('Acesso nao conferido:', err.message));
    if (tinha || qual === 'motorista') await pedirNaPorta(pedirLogin, qual, tinha ? 'Sua entrada venceu ou a senha mudou. Entre de novo.' : '');
  }

  // Ultima localizacao de cada motorista no dia, para o mapa dos paineis.
  // Chame depois de liberada a tela; avisa so' quando algo muda.
  function acompanharPosicoes(dia, aoMudar) {
    // O supervisor de vendas nao ve onde o caminhao esta' (decisao da empresa,
    // 30/12/2026 e 01/01/2027). Vale para quem abrir a tela dele e para os dias antigos.
    if (/\/vendas(\.html)?$/.test(location.pathname)) return;
    let antes = '', ultima = 0, relogio = null;
    const buscar = async () => {
      if (document.hidden || Date.now() - ultima < 55000) return;
      ultima = Date.now();
      const sessao = abre('painel') ? login().sessao : sessionStorage.getItem('painel_desbloqueado');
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

  // 'Pedido 8, NF 123 · Pedido 9, sem nota'. So' ha' notas nos dias montados
  // pelos Pedidos a partir de 27/12/2026; nos outros devolve ''.
  function pedidosENotas(p) {
    return Object.entries(p.notas || {}).sort().map(([pedido, notas]) =>
      'Pedido ' + parseInt(pedido, 10) + ', ' + (notas.length ? 'NF ' + notas.join(' e ') : 'sem nota')).join(' · ');
  }

  return { icone, bonito, pedidosENotas, acompanharPosicoes, pedir, sair, mostrar, fechar, mostrarQuem, recusa,
    entrada, outroAcesso, venceu, avisar, rotaDeOutro,
    guardar: r => gravar('acesso_login', { sessao: r.sessao, usuario: r.usuario }),
    entrarDeNovo: (qual, texto) => new Promise(ok => pedirLogin(qual, () => { fechar(); mostrarQuem(); ok(); }, texto)),
    exigir: qual => qual === 'motorista' ? motorista() : gestao(qual) };
})();
