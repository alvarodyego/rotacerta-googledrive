// Parte de "aplicativo" das telas do motorista: instalar, abrir sem internet
// e trocar a rota aberta quando sai uma nova. O visual esta' em app.css.
(function () {
  const RAIZ = new URL('./', document.currentScript.src);
  const lista = document.querySelector('.lista-rotas');
  const naTelaInicial = location.pathname === RAIZ.pathname || location.pathname === RAIZ.pathname + 'index.html';
  const instalado = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const iphone = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

  function criar(tag, classe, texto) {
    const el = document.createElement(tag);
    el.className = classe;
    if (texto) el.textContent = texto;
    return el;
  }

  if (instalado) {
    document.documentElement.classList.add('instalado');
    const voltar = document.querySelector('.voltar');
    if (voltar) {
      voltar.setAttribute('aria-label', 'Voltar para todas as rotas');
      document.querySelector('header').prepend(voltar);
    }
  }

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register(RAIZ + 'sw.js').catch(err => console.error('Sem modo offline:', err));
    if (naTelaInicial && lista) {
      navigator.serviceWorker.ready.then(reg => reg.active.postMessage({
        rotas: [...lista.querySelectorAll('a')].map(a => a.href)
      }));
    }
  }

  // ---- aviso de rota nova ou de falta de internet ----
  const barra = criar('button', 'barra-app');
  barra.type = 'button';
  barra.hidden = true;
  document.body.appendChild(barra);
  let acaoBarra = null;
  barra.addEventListener('click', () => { if (acaoBarra) acaoBarra(); });
  function mostrarBarra(texto, tipo, acao) {
    barra.textContent = texto;
    barra.className = 'barra-app ' + tipo;
    acaoBarra = acao;
    barra.hidden = false;
  }

  // O que importa na tela: paradas, ordem, lista e avisos. O horario de
  // "Atualizado em" fica de fora, porque muda mesmo com a rota igual.
  function conteudo(doc) {
    return [...doc.querySelectorAll('script:not([src]), .aviso-linha-reta, .lista-rotas li')]
      .map(el => el.textContent.trim()).join('\n');
  }
  const conteudoAberto = conteudo(document);
  let ultimaConferencia = Date.now();
  let mudou = false;

  async function conferir() {
    if (mudou) return;
    ultimaConferencia = Date.now();
    const endereco = location.origin + location.pathname;
    let resposta;
    try {
      resposta = await fetch(endereco, { cache: 'no-cache', headers: { 'x-conferir': '1' } });
    } catch (err) {
      const sub = document.querySelector('header .sub');
      mostrarBarra('Sem internet. ' + (sub ? sub.textContent + '.' : 'Rota guardada no celular.') +
        ' Toque para tentar de novo.', 'sem-internet', conferir);
      return;
    }
    if (resposta.status === 404) {
      mudou = true;
      mostrarBarra('Esta rota mudou. Toque para ver a lista de rotas.', 'nova', () => { location.href = RAIZ + 'index.html'; });
      return;
    }
    if (!resposta.ok) return;
    const novo = new DOMParser().parseFromString(await resposta.clone().text(), 'text/html');
    if (conteudo(novo) === conteudoAberto) { barra.hidden = true; return; }
    mudou = true;
    try { await (await caches.open('paginas')).put(location.pathname, resposta); } catch (err) { /* sem copia */ }
    // Na lista troca direto; na rota espera o toque, para nao pular a tela
    // enquanto o motorista marca uma entrega.
    if (lista) location.reload();
    else mostrarBarra('Esta rota foi atualizada. Toque para ver.', 'nova', () => location.reload());
  }

  if (document.documentElement.hasAttribute('data-guardada')) conferir();
  setInterval(() => { if (!document.hidden) conferir(); }, 5 * 60000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - ultimaConferencia > 30000) conferir();
  });
  addEventListener('online', conferir);
  addEventListener('offline', conferir);

  // ---- pesquisa de cliente ----
  if (lista) montarPesquisa();
  else mostrarCliente();

  // Procura em todas as rotas da lista aberta, pelas proprias paginas das
  // rotas (que ja' ficam guardadas no celular, entao funciona sem internet).
  function montarPesquisa() {
    const limpar = t => String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const abrir = criar('button', 'btn-pesquisa');
    abrir.type = 'button';
    abrir.setAttribute('aria-label', 'Pesquisar cliente');
    abrir.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/></svg>';
    document.querySelector('header').append(abrir);

    const tela = criar('dialog', 'pesquisa');
    const topo = criar('div', 'pesquisa-topo');
    const campo = criar('input', '');
    campo.type = 'search';
    campo.placeholder = 'Nome, código ou pedido';
    campo.setAttribute('aria-label', 'Pesquisar cliente');
    const fechar = criar('button', '', 'Fechar');
    fechar.type = 'button';
    const situacao = criar('p', 'pesquisa-situacao');
    situacao.setAttribute('role', 'status');
    const achados = criar('ul', 'pesquisa-achados');
    topo.append(campo, fechar);
    tela.append(topo, situacao, achados);
    document.body.append(tela);

    let clientes = null;
    let falhas = 0;
    async function carregar() {
      falhas = 0;
      const partes = await Promise.all([...lista.querySelectorAll('li')].map(async li => {
        const a = li.querySelector('a');
        try {
          const r = await fetch(a.href);
          if (!r.ok) throw new Error(r.status);
          const paradas = JSON.parse((await r.text()).match(/const PARADAS = (\[.*\]);/)[1]);
          const rota = a.querySelector('.placa').textContent + ' · ' + a.querySelector('.nome').firstChild.textContent;
          return paradas.map(p => ({ li, p, rota, href: a.href,
            texto: limpar([p.cliente, p.codigo, p.pedido, p.endereco].join(' ')) }));
        } catch (err) {
          falhas++;
          return [];
        }
      }));
      clientes = partes.flat();
      procurar();
    }

    function procurar() {
      achados.textContent = '';
      const palavras = limpar(campo.value).split(/\s+/).filter(Boolean);
      if (!clientes) { situacao.textContent = 'Carregando os clientes...'; return; }
      const aviso = falhas ? ' ' + falhas + ' rota(s) não carregaram; confira a internet.' : '';
      // Rota excluida pelo administrativo fica escondida na lista.
      const visiveis = clientes.filter(c => c.li.style.display !== 'none');
      if (!palavras.length) { situacao.textContent = visiveis.length + ' entregas nesta data.' + aviso; return; }
      const encontrados = visiveis.filter(c => palavras.every(w => c.texto.includes(w)));
      // Quem tem a palavra no nome vem antes de quem so' tem no endereco.
      const noNome = c => palavras.every(w => limpar(c.p.cliente).includes(w));
      encontrados.sort((a, b) => noNome(b) - noNome(a));
      situacao.textContent = (encontrados.length ? encontrados.length + ' encontrada(s).' +
        (encontrados.length > 50 ? ' Mostrando as 50 primeiras.' : '') : 'Nenhum cliente encontrado nesta data.') + aviso;
      encontrados.slice(0, 50).forEach(c => {
        const li = document.createElement('li');
        const a = criar('a', '');
        a.href = c.href + '#cliente=' + encodeURIComponent(c.p.codigo);
        a.append(criar('b', '', c.p.cliente), criar('span', '', c.p.endereco),
          criar('small', '', c.rota + ' · código ' + c.p.codigo));
        li.append(a);
        achados.append(li);
      });
    }

    abrir.addEventListener('click', () => {
      tela.showModal();
      campo.focus();
      procurar();
      if (!clientes || falhas) carregar();
    });
    fechar.addEventListener('click', () => tela.close());
    campo.addEventListener('input', procurar);
  }

  // Na rota aberta pela pesquisa, vai ate' o cliente e destaca o cartao.
  function mostrarCliente() {
    if (!location.hash.startsWith('#cliente=')) return;
    const codigo = decodeURIComponent(location.hash.slice(9));
    let tentativas = 0;
    const relogio = setInterval(() => {
      const el = [...document.querySelectorAll('.parada .codigo')].find(c => c.textContent.trim().endsWith(' ' + codigo));
      if (el) {
        const parada = el.closest('.parada');
        parada.classList.add('destaque');
        parada.scrollIntoView({ block: 'start' });
      }
      if (el || ++tentativas > 100) clearInterval(relogio);
    }, 200);
  }

  // ---- instalar ----
  if (!lista) return;
  const main = document.querySelector('main');

  function cartao(titulo, texto) {
    const c = criar('section', 'cartao-app');
    const icone = document.createElement('img');
    icone.src = RAIZ + 'assets/icone-192.png';
    icone.alt = '';
    const corpo = criar('div', 'cartao-app-corpo');
    corpo.append(criar('b', '', titulo), criar('p', '', texto));
    c.append(icone, corpo);
    main.prepend(c);
    return { c, corpo };
  }

  if (instalado) {
    // No iPhone o aplicativo instalado nao enxerga o que o Safari guardou,
    // entao o link dos telefones precisa ser colado aqui dentro uma vez.
    const falta = [];
    if (!localStorage.getItem('telefones_vendedores')) falta.push('dos vendedores');
    if (!localStorage.getItem('chave_telefones_clientes')) falta.push('dos clientes');
    if (iphone && falta.length) {
      const { corpo } = cartao('Telefones ' + falta.join(' e '),
        'Copie o link dos telefones ' + falta[0] + ' que o administrativo mandou e cole aqui. É só uma vez.');
      const campo = criar('input', '');
      campo.placeholder = 'Cole o link aqui';
      campo.setAttribute('aria-label', 'Link dos telefones');
      const botao = criar('button', 'btn-app', 'Guardar telefones');
      botao.type = 'button';
      botao.addEventListener('click', () => {
        const i = campo.value.search(/#(tel|clientes)=/);
        if (i < 0) { campo.value = ''; campo.placeholder = 'Link incompleto. Cole de novo'; return; }
        location.hash = campo.value.slice(i).trim();
        location.reload();
      });
      corpo.append(campo, botao);
    }
    return;
  }

  let aberto = null;
  function oferecer(texto, instalar) {
    if (aberto) aberto.remove();
    const { c, corpo } = cartao('Instale o Rota Certa', texto);
    aberto = c;
    if (!instalar) return;
    const botao = criar('button', 'btn-app', 'Instalar aplicativo');
    botao.type = 'button';
    botao.addEventListener('click', instalar);
    corpo.append(botao);
  }

  addEventListener('beforeinstallprompt', e => {
    e.preventDefault();
    oferecer('Fica com ícone próprio, abre em tela cheia e mostra a rota mesmo sem internet.', async () => {
      e.prompt();
      const { outcome } = await e.userChoice;
      // O navegador so' deixa usar o pedido uma vez.
      if (outcome !== 'accepted') { aberto.remove(); aberto = null; }
    });
  });
  addEventListener('appinstalled', () => {
    if (aberto) aberto.remove();
    aberto = cartao('Aplicativo instalado', 'Feche esta tela e abra pelo ícone Rota Certa.').c;
  });
  if (iphone) {
    oferecer('No Safari, toque em Compartilhar (quadrado com a seta para cima) e depois em "Adicionar à Tela de Início".');
  }
})();
