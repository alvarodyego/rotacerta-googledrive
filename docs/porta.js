// A porta do Rota Certa. O site, publico, so' tem esta casca: as paginas das
// rotas ficam no servico "rotas" (supabase/rotas) e vem depois do login.
// index.html, painel.html, 404.html etc. sao todos a mesma casca: ela ve o
// endereco aberto, pede a entrada se precisar (acesso.js), busca a pagina e a
// escreve no lugar. O 404.html atende os enderecos das rotas e dos dias.
// A pagina fica guardada no celular, para abrir sem internet, ate' a pessoa sair.
window.Porta = window.Porta || (function () {
  const SERVICO = 'https://nehrokxgytzigccwmtru.supabase.co/functions/v1/rotas?forceFunctionRegion=sa-east-1';
  const RAIZ = new URL('./', document.currentScript.src);
  const PAGINA = /^(?:(?:guarai|araguatins)\/)?(?:historico\/\d{4}-\d\d-\d\d\/)?(?:(index|painel|vendas|analista|admin)\.html|(rotas)\/[^/]+\.html)$/;
  const GUARDA = 'rotas-guardadas';  // o sw.js nao apaga esta
  const POR_VEZ = 40, ESPERA_MS = 6000, LIMITE_MS = 25000, DIAS_GUARDADOS = 70;
  const ler = chave => { try { return JSON.parse(localStorage.getItem(chave)); } catch (e) { return null; } };
  const sessoes = () => {
    const eu = ler('acesso_login');
    const antiga = ['painel_desbloqueado', 'analista_desbloqueado'].map(c => sessionStorage.getItem(c)).find(v => v && v !== 'sim');
    return { dono: eu ? eu.usuario.codigo : antiga ? 'gestao' : '', sessao: eu ? eu.sessao : '', antiga: antiga || '' };
  };

  // Caminho da pagina dentro do site, ou null se nao for uma das guardadas.
  function caminhoDe(endereco) {
    const url = new URL(endereco, location.href);
    if (url.origin !== RAIZ.origin || !url.pathname.startsWith(RAIZ.pathname)) return null;
    let c;
    try { c = decodeURIComponent(url.pathname.slice(RAIZ.pathname.length)); } catch (e) { return null; }
    if (c === '' || c.endsWith('/')) c += 'index.html';
    return PAGINA.test(c) ? c : null;
  }

  // ---- paginas guardadas neste aparelho, so' para quem as recebeu ----
  const chave = c => RAIZ + c.split('/').map(encodeURIComponent).join('/');
  const abrirGuarda = () => window.caches ? caches.open(GUARDA).catch(() => null) : Promise.resolve(null);
  async function guardada(c, dono) {
    const g = await abrirGuarda(), r = g && await g.match(chave(c));
    return r && decodeURIComponent(r.headers.get('x-dono')) === dono ? { html: await r.text(), r: r.headers.get('x-resumo') } : null;
  }
  async function guardar(c, dono, html, r) {
    const g = await abrirGuarda();
    if (!g) return;
    try {
      await g.put(chave(c), new Response(html, { headers: { 'content-type': 'text/html; charset=utf-8', 'x-dono': encodeURIComponent(dono), 'x-resumo': r } }));
    } catch (err) { console.warn('Sem espaco para guardar a rota:', err.name); }
  }
  const tirar = async c => { const g = await abrirGuarda(); if (g) await g.delete(chave(c)); };
  const limpar = async () => { if (window.caches) await caches.delete(GUARDA).catch(() => {}); };
  async function arrumar() {
    const g = await abrirGuarda(), limite = new Date(Date.now() - DIAS_GUARDADOS * 864e5).toISOString().slice(0, 10);
    for (const pedido of g ? await g.keys() : []) {
      const dia = (pedido.url.match(/historico\/(\d{4}-\d\d-\d\d)\//) || [])[1];
      if (dia && dia < limite) await g.delete(pedido);
    }
  }

  // ---- busca no servico: os pedidos do mesmo instante vao juntos ----
  let fila = new Map();
  function buscar(c) {
    if (!fila.size) setTimeout(() => {
      const todos = [...fila];
      fila = new Map();
      while (todos.length) mandar(todos.splice(0, POR_VEZ));
    }, 10);
    if (!fila.has(c)) {
      const p = {};
      p.promessa = new Promise((ok, falha) => Object.assign(p, { ok, falha }));
      fila.set(c, p);
    }
    return fila.get(c).promessa;
  }
  // Cada um recebe { status, html }. Falha com .status 401 = entrar de novo; sem .status = sem internet.
  async function mandar(parte) {
    const { dono, sessao, antiga } = sessoes();
    try {
      const tenho = new Map(await Promise.all(parte.map(async ([c]) => [c, await guardada(c, dono)])));
      const corta = new AbortController(), relogio = setTimeout(() => corta.abort(), LIMITE_MS);
      let r, dados;
      try {
        r = await foraDaqui(SERVICO, { method: 'POST', headers: { 'content-type': 'application/json' }, signal: corta.signal,
          body: JSON.stringify({ sessao, antiga, paginas: parte.map(([c]) => ({ c, r: (tenho.get(c) || {}).r })) }) });
        dados = await r.json().catch(() => ({}));
      } finally { clearTimeout(relogio); }
      if (!r.ok) throw Object.assign(new Error(dados.erro || 'O serviço de rotas não respondeu.'), r.status === 401 ? { status: 401 } : {});
      await Promise.all(parte.map(async ([c, p]) => {
        const x = dados.paginas[c] || { status: 404 };
        if (x.status === 200) await guardar(c, dono, x.html, x.r);
        else if (x.status === 304) Object.assign(x, { status: 200, html: tenho.get(c).html });
        else await tirar(c);
        p.ok(x);
      }));
    } catch (err) { parte.forEach(([, p]) => p.falha(err)); }
  }

  // As telas leem umas as outras (pesquisa, outras revendas, dias antigos). O
  // pedido que seria ao site passa a ser ao servico, sem mudar quem pede.
  const foraDaqui = window.fetch.bind(window);
  window.fetch = async function (pedido, opcoes) {
    const metodo = (opcoes && opcoes.method) || pedido.method || 'GET';
    const c = metodo === 'GET' ? caminhoDe(pedido.url || pedido) : null;
    if (!c) return foraDaqui(pedido, opcoes);
    const conferindo = new Headers((opcoes && opcoes.headers) || undefined).has('x-conferir');
    let x;
    try { x = await buscar(c); } catch (err) {
      if (err.status) return new Response('', { status: err.status });
      const copia = conferindo ? null : await guardada(c, sessoes().dono);
      if (!copia) throw new TypeError('Sem internet: ' + err.message);
      x = { status: 200, html: copia.html };
    }
    return new Response(x.status === 200 ? x.html : '', { status: x.status, headers: { 'content-type': 'text/html; charset=utf-8' } });
  };

  // ---- abrir a tela do endereco ----
  const comum = nome => new Promise((ok, falha) => {
    const s = Object.assign(document.createElement('script'), { src: RAIZ + nome, onload: ok, onerror: () => falha(new Error('Sem ' + nome)) });
    document.head.append(s);
  });
  function escrever(html, daCopia) {
    // Marca a pagina para o app.js avisar que ela e' a copia do celular.
    if (daCopia) html = html.replace('<html ', '<html data-guardada ');
    document.open();
    document.write(html);
    document.close();
  }
  const naLista = () => { location.href = RAIZ + ((caminhoDe(location.href) || '').match(/^(guarai|araguatins)\//) || [''])[0] + 'index.html'; };

  async function abrir() {
    const c = caminhoDe(location.href);
    await comum('acesso.js');
    if (!c) return Acesso.mostrar({ titulo: 'Página não encontrada', texto: 'Confira o endereço ou abra a lista de rotas.', campos: [], botao: 'Ver as rotas', enviar: async () => naLista() });
    const [, tela, rota] = c.match(PAGINA);
    const qual = rota || tela === 'index' ? 'motorista' : tela;
    for (;;) {
      await Acesso.entrada(qual);
      const { dono } = sessoes();
      const pedida = buscar(c), demora = new Promise(ok => setTimeout(ok, ESPERA_MS));
      let x = null, erro = null;
      try { x = await Promise.race([pedida, demora]); } catch (err) { erro = err; }
      if (erro && erro.status === 401) { await Acesso.venceu(qual); continue; }
      if (!x) {
        const copia = await guardada(c, dono);
        if (copia) { pedida.catch(() => {}); return escrever(copia.html, true); }
        try { x = await pedida; } catch (err) { erro = err; }
        if (!x && erro.status === 401) { await Acesso.venceu(qual); continue; }
      }
      if (x && x.status === 200) { arrumar(); return escrever(x.html); }
      if (!x) {
        await Acesso.avisar({ titulo: 'Sem conexão', texto: 'Esta tela ainda não estava guardada no aparelho. Confira a internet e tente de novo.', botao: 'Tentar de novo' });
        continue;
      }
      if (x.status === 403 && qual === 'motorista') return Acesso.rotaDeOutro();
      if (x.status === 403) { await Acesso.outroAcesso(qual); continue; }
      return Acesso.mostrar({ titulo: rota ? 'Esta rota saiu da lista' : 'Nenhuma rota nesta data', campos: [], botao: 'Ver as rotas do dia',
        texto: rota ? 'Ela mudou de motorista ou de placa, ou já saíram as rotas do dia seguinte.' : 'Não há rotas publicadas neste endereço.', enviar: async () => naLista() });
    }
  }

  // A lista do dia manda os enderecos das rotas, para abrirem na rua mesmo sem sinal.
  const adiantar = enderecos => Promise.all(enderecos.map(caminhoDe).filter(Boolean).map(c => buscar(c).catch(() => {})));

  return { abrir, limpar, adiantar };
})();
if (document.documentElement.hasAttribute('data-porta')) {
  Porta.abrir().catch(err => {
    console.error(err);
    document.getElementById('abrindo').innerHTML = 'Não foi possível abrir. Confira a internet.<br><br><a href="">Tentar de novo</a>';
  });
}
