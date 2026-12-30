// Parte de "aplicativo" das telas do motorista: instalar, abrir sem internet
// e trocar a rota aberta quando sai uma nova. O visual esta' em app.css.
(function () {
  const RAIZ = new URL('./', document.currentScript.src);
  // Pasta da revenda aberta: '' em Araguaina (ver revendas.py).
  const PASTA = (location.pathname.slice(RAIZ.pathname.length).match(/^(guarai|araguatins)\//) || [''])[0];
  const lista = document.querySelector('.lista-rotas');
  const naTelaInicial = [RAIZ.pathname + PASTA, RAIZ.pathname + PASTA + 'index.html'].includes(location.pathname);
  const instalado = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const iphone = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

  function criar(tag, classe, texto) {
    const el = document.createElement(tag);
    el.className = classe;
    if (texto) el.textContent = texto;
    return el;
  }

  // Codigo e senha do motorista, quando ligados no painel de senhas (acesso.js).
  const acesso = document.createElement('script');
  acesso.src = RAIZ + 'acesso.js';
  const acessoPronto = new Promise(ok => { acesso.onload = ok; });
  acessoPronto.then(() => Acesso.exigir('motorista'));
  document.head.append(acesso);

  // Registra onde o aparelho estava ao abrir a rota (quem chama e' a pagina).
  // Vai para o servico de senhas, onde so' a gestao le. Tambem substitui a
  // versao que as paginas ate' 30/12/2026 trazem, que gravava no Firestore
  // aberto. Falha em silencio: nunca atrapalha a rota.
  /* global DIA_BANCO, DATA_ISO, ROTA_ID, NUMERO_MOTORISTA, motoristaAtual, veiculoAtual */
  window.registrarLocalizacao = function () {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(async pos => {
      try {
        await acessoPronto;
        await Acesso.pedir({ acao: 'posicao',
          dia: typeof DIA_BANCO === 'undefined' ? DATA_ISO : DIA_BANCO,
          rota_id: ROTA_ID,
          rotulo: rotuloAtual(),
          numero_motorista: String((typeof motoristaAtual === 'undefined' ? NUMERO_MOTORISTA : motoristaAtual) || ''),
          veiculo: typeof veiculoAtual === 'undefined' ? '' : veiculoAtual,
          lat: pos.coords.latitude, lon: pos.coords.longitude, precisao_m: pos.coords.accuracy,
          aparelho: navigator.userAgent });
      } catch (err) {
        console.warn('Localizacao nao registrada:', err.message);
      }
    }, err => console.warn('Localizacao indisponivel ou nao autorizada:', err.message),
    { enableHighAccuracy: false, timeout: 8000, maximumAge: 120000 });
  };
  if (window.rotaAberta) registrarLocalizacao();  // a rota abriu antes deste arquivo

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

  const diaDe = doc => (doc.documentElement.innerHTML.match(/const DATA_ISO = '(\d{4}-\d\d-\d\d)'/) || [])[1];
  const diaAberto = lista ? '' : diaDe(document);
  const copiaDoDia = () => RAIZ + PASTA + 'historico/' + diaAberto + '/rotas/' + location.pathname.split('/').pop();
  const irParaODia = () => { location.href = copiaDoDia(); };
  const emBr = iso => iso.split('-').reverse().slice(0, 2).join('/');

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
      if (diaAberto && !location.pathname.includes('/historico/')) {
        const doDia = await fetch(copiaDoDia(), { cache: 'no-cache' }).catch(() => null);
        if (doDia && doDia.ok) {
          mostrarBarra('Já saíram as rotas do dia seguinte. Esta é a de ' + emBr(diaAberto) +
            ': pode terminar. Toque para continuar nela.', 'nova', irParaODia);
          return;
        }
      }
      mostrarBarra('Esta rota mudou. Toque para ver a lista de rotas.', 'nova', () => { location.href = RAIZ + PASTA + 'index.html'; });
      return;
    }
    if (!resposta.ok) return;
    const novo = new DOMParser().parseFromString(await resposta.clone().text(), 'text/html');
    if (conteudo(novo) === conteudoAberto) { barra.hidden = true; return; }
    mudou = true;
    // As 17h o mesmo endereco passa a ter a rota do dia seguinte, e ainda ha'
    // caminhao entregando a de hoje: leva para a copia do dia que esta' aberto.
    const diaNovo = diaDe(novo);
    if (diaAberto && diaNovo && diaNovo !== diaAberto) {
      mostrarBarra('Saiu a rota de ' + emBr(diaNovo) + '. Esta é a de ' + emBr(diaAberto) +
        ': pode terminar. Toque para continuar nela.', 'nova', irParaODia);
      return;
    }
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
  const limpar = t => String(t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  const palavrasDe = t => limpar(t).split(/\s+/).filter(Boolean);
  const LUPA = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21"/></svg>';
  if (lista) montarPesquisa();
  else {
    if (document.getElementById('listaParadas')) montarFiltroDaRota();
    mostrarCliente();
    if (window.mapaDaRota) mostrarPosicao();
    else addEventListener('mapa-pronto', mostrarPosicao, { once: true });
    montarFotos().catch(err => console.error('Foto do local indisponivel:', err));
  }

  // Dentro da rota: o que for digitado deixa na tela so' as paradas que combinam.
  function montarFiltroDaRota() {
    const caixa = criar('div', 'campo-pesquisa');
    caixa.innerHTML = LUPA;
    const campo = criar('input', '');
    campo.type = 'search';
    campo.placeholder = 'Pesquisar cliente nesta rota';
    campo.setAttribute('aria-label', campo.placeholder);
    caixa.append(campo);
    const situacao = criar('p', 'pesquisa-situacao');
    situacao.setAttribute('role', 'status');
    situacao.hidden = true;
    document.querySelector('header').after(caixa, situacao);
    campo.addEventListener('input', () => {
      const palavras = palavrasDe(campo.value);
      let total = 0;
      document.querySelectorAll('.parada').forEach(li => {
        const texto = limpar([...li.querySelectorAll('.cliente, .codigo, .endereco')].map(e => e.textContent).join(' '));
        const combina = palavras.every(w => texto.includes(w));
        li.classList.toggle('fora-da-pesquisa', !combina);
        if (combina) total++;
      });
      situacao.hidden = !palavras.length;
      situacao.textContent = total ? total + ' encontrada(s) nesta rota.' : 'Nenhum cliente encontrado nesta rota.';
      // Sem o mapa na frente, o resultado aparece logo abaixo do campo.
      document.documentElement.classList.toggle('pesquisando', palavras.length > 0);
      if (!palavras.length) dispatchEvent(new Event('resize'));  // o mapa se redesenha
    });
    campo.addEventListener('keydown', e => { if (e.key === 'Enter') campo.blur(); });
  }

  // Procura em todas as rotas da lista aberta, pelas proprias paginas das
  // rotas (que ja' ficam guardadas no celular, entao funciona sem internet).
  function montarPesquisa() {
    const abrir = criar('button', 'campo-pesquisa');
    abrir.type = 'button';
    abrir.innerHTML = LUPA + '<span>Pesquisar cliente, código ou pedido</span>';
    document.querySelector('header').after(abrir);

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
      const palavras = palavrasDe(campo.value);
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

  // ---- caminhao ao vivo, so' no aparelho liberado do supervisor ----
  // O celular do motorista nao tem a chave e nem baixa este arquivo.
  let liberado = false;
  try { liberado = !!localStorage.getItem('acesso_caminhoes'); } catch (e) { /* sem armazenamento */ }
  if (liberado && document.getElementById('listaParadas')) {
    const s = document.createElement('script');
    s.src = RAIZ + 'caminhoes.js';
    document.body.append(s);
  }

  // ---- posicao do motorista andando no mapa da rota ----
  // Fica so' na tela deste celular: o site e o banco sao abertos, entao a
  // posicao ao vivo NAO pode ser gravada nem enviada a lugar nenhum.
  function mostrarPosicao() {
    if (!navigator.geolocation) return;
    const { mapa, pontos } = window.mapaDaRota;
    const APROXIMADA_M = 1000;  // sem GPS, o celular estima pela rede
    const VELHA_MS = 120000;    // sem posicao nova: a bolinha fica cinza

    const faixa = criar('div', 'faixa-posicao');
    const botao = criar('button', 'btn-posicao', 'Seguir minha posição');
    botao.type = 'button';
    botao.disabled = true;
    const proxima = criar('button', 'proxima-parada');
    proxima.type = 'button';
    const situacao = criar('p', 'posicao-situacao');
    situacao.setAttribute('role', 'status');
    faixa.append(proxima, situacao, botao);
    document.getElementById('mapa').after(faixa);

    let ponto = null, margem = null, ultima = null, momento = 0;
    let escuta = null, seguindo = false, erro = '';

    function paradaSeguinte() {
      return paradasEfetivas.find(p => !lerStatus(p.codigo)) ||
        paradasEfetivas.find(p => lerStatus(p.codigo) === 'fechado');
    }

    function pintar() {
      const p = paradaSeguinte();
      const velha = !ultima || Date.now() - momento > VELHA_MS;
      const aproximada = ultima && ultima.accuracy > APROXIMADA_M;
      proxima.disabled = !p;
      proxima.textContent = p ? (lerStatus(p.codigo) ? 'Voltar em: ' : 'Próxima: ') + p.seq + '. ' + p.cliente
        : 'Todas as paradas foram marcadas.';
      if (p && !velha && !aproximada) {
        const m = mapa.distance([ultima.latitude, ultima.longitude], [p.lat, p.lon]);
        proxima.append(criar('small', '', (m < 1000 ? Math.round(m / 10) * 10 + ' m'
          : (m / 1000).toFixed(1).replace('.', ',') + ' km') + ' em linha reta'));
      }
      situacao.textContent = erro || (!ultima ? 'Procurando a sua posição...'
        // Pode ser falta de sinal ou so' o caminhao parado: diz apenas a hora.
        : velha ? 'Última posição recebida às ' +
          new Date(momento).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) + '.'
        : aproximada ? 'Posição aproximada. Ligue o GPS do celular para ver o lugar certo.' : '');
      if (ponto) ponto.getElement().classList.toggle('velha', velha);
      botao.disabled = !ultima;
      botao.textContent = seguindo ? 'Ver a rota inteira' : 'Seguir minha posição';
    }

    function chegou(pos) {
      ultima = pos.coords;
      momento = Date.now();
      erro = '';
      const aqui = [ultima.latitude, ultima.longitude];
      if (!ponto) {
        margem = L.circle(aqui, { radius: ultima.accuracy, color: '#0284c7', weight: 1, fillOpacity: .12, interactive: false }).addTo(mapa);
        ponto = L.marker(aqui, { zIndexOffset: 1000, interactive: false,
          icon: L.divIcon({ className: 'minha-posicao', html: '<i></i><b></b>', iconSize: [24, 24], iconAnchor: [12, 12] }) }).addTo(mapa);
      }
      ponto.setLatLng(aqui);
      margem.setLatLng(aqui).setRadius(ultima.accuracy);
      // A seta so' vale andando; parado, o celular nao sabe para onde aponta.
      const seta = ponto.getElement().querySelector('i');
      const andando = ultima.speed > 1 && Number.isFinite(ultima.heading);
      seta.hidden = !andando;
      if (andando) seta.style.transform = 'rotate(' + ultima.heading + 'deg)';
      if (seguindo) mapa.panTo(aqui);
      pintar();
    }

    function falhou(err) {
      // Sem sinal por um momento nao e' erro: a escuta continua sozinha.
      erro = err.code === 1 ? 'Para ver a sua posição no mapa, permita a localização para este site no celular.' : '';
      pintar();
    }

    // Com a tela apagada ou em outro aplicativo, desliga para poupar bateria.
    function ligarOuDesligar() {
      if (document.hidden) {
        if (escuta !== null) navigator.geolocation.clearWatch(escuta);
        escuta = null;
      } else if (escuta === null) {
        escuta = navigator.geolocation.watchPosition(chegou, falhou, { enableHighAccuracy: true, maximumAge: 5000 });
      }
      pintar();
    }

    botao.addEventListener('click', () => {
      seguindo = !seguindo;
      if (seguindo) mapa.setView([ultima.latitude, ultima.longitude], Math.max(mapa.getZoom(), 16));
      else mapa.fitBounds(pontos, { padding: [30, 30] });
      pintar();
    });
    mapa.on('dragstart', () => { seguindo = false; pintar(); });
    proxima.addEventListener('click', () => {
      const li = document.getElementById('listaParadas').children[paradasEfetivas.indexOf(paradaSeguinte())];
      if (li) li.scrollIntoView({ block: 'start' });
    });
    document.getElementById('listaParadas').addEventListener('click', () => setTimeout(pintar));
    document.addEventListener('visibilitychange', ligarOuDesligar);
    setInterval(pintar, 15000);
    ligarOuDesligar();
  }

  // ---- foto do local em Devolucao e em Voltar depois / Fechado ----
  // O site e o banco de marcacoes sao abertos, entao a foto sai do celular ja'
  // cifrada com a chave publica do robo (foto-chave.json). So' o robo abre, e
  // grava na biblioteca restrita do SharePoint (receber_fotos.py).
  // db, DATA_ISO e paradasEfetivas vem da pagina da rota.
  async function montarFotos() {
    const ol = document.getElementById('listaParadas');
    if (!ol || typeof db === 'undefined' || !db || !window.crypto || !crypto.subtle) return;
    // Pagina antiga (ate' 28/12/2026) nao guarda o envio feito sem internet:
    // a foto se perderia ao fechar a tela.
    if (![...document.scripts].some(s => s.textContent.includes('enablePersistence'))) return;
    const r = await fetch(RAIZ + 'foto-chave.json');
    if (!r.ok) return;  // o robo ainda nao criou a chave
    const publica = await crypto.subtle.importKey('spki', deBase64((await r.json()).chave),
      { name: 'RSA-OAEP', hash: 'SHA-256' }, false, ['encrypt']);
    const montar = () => [...ol.children].forEach((li, i) => {
      if (!li.querySelector('.foto-local')) montarFoto(li, paradasEfetivas[i], publica);
    });
    new MutationObserver(montar).observe(ol, { childList: true });
    montar();
  }

  function deBase64(texto) {
    return Uint8Array.from(atob(texto), c => c.charCodeAt(0));
  }

  const SITUACOES_FOTO = { devolucao: 'DEVOLUÇÃO', fechado: 'VOLTAR DEPOIS / FECHADO' };

  function montarFoto(li, p, publica) {
    const chave = 'foto_' + PASTA + DATA_ISO + '_' + p.codigo;
    const caixa = criar('div', 'foto-local');
    const campo = document.createElement('input');
    campo.type = 'file';
    campo.accept = 'image/*';
    campo.setAttribute('capture', 'environment');  // abre direto a camera
    campo.hidden = true;
    const botao = criar('button', 'btn-foto');
    botao.type = 'button';
    const aviso = criar('p', 'foto-aviso');
    aviso.setAttribute('role', 'status');
    caixa.append(campo, botao, aviso);
    li.querySelector('.status-botoes').after(caixa);

    const pintar = (texto, erro) => {
      const [situacao, hora] = (localStorage.getItem(chave) || '').split('|');
      botao.textContent = situacao ? 'Bater outra foto' : 'Bater foto do local';
      aviso.textContent = texto || (situacao === 'enviada' ? 'Foto das ' + hora + ' enviada.' :
        situacao ? 'Foto das ' + hora + ' guardada no celular. Vai sozinha quando houver internet.' : '');
      aviso.classList.toggle('erro', !!erro);
    };
    const enviada = marca => {
      if (localStorage.getItem(chave) === marca) localStorage.setItem(chave, marca.replace('guardada', 'enviada'));
      pintar();
    };
    pintar();
    const antes = localStorage.getItem(chave) || '';
    if (antes.startsWith('guardada')) db.waitForPendingWrites().then(() => enviada(antes));

    botao.addEventListener('click', () => campo.click());
    campo.addEventListener('change', async () => {
      const arquivo = campo.files[0];
      campo.value = '';
      const situacao = lerStatus(p.codigo);
      if (!arquivo || !SITUACOES_FOTO[situacao]) return;
      botao.disabled = true;
      pintar('Preparando a foto...');
      try {
        const agora = new Date();
        const local = await ondeEstou();
        const jpeg = await prepararImagem(arquivo, p, agora, local, situacao);
        const dados = { codigo: p.codigo, cliente: p.cliente, rota: rotuloAtual(), dia: DATA_ISO, revenda: PASTA.slice(0, -1), situacao,
          tirada_em: agora.toISOString(), ...local };
        const doc = await cifrar(publica, dados, jpeg);
        const marca = 'guardada|' + agora.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
        const antiga = localStorage.getItem(chave);
        // Sem o campo "data": as telas que leem as marcacoes nao baixam a foto.
        const envio = db.collection('status_entregas')
          .doc('foto_' + DATA_ISO + '_' + p.codigo + '_' + agora.getTime()).set(doc);
        localStorage.setItem(chave, marca);
        pintar();
        envio.then(() => enviada(marca), err => {
          console.error('Falha ao enviar a foto:', err);
          if (localStorage.getItem(chave) === marca) {
            if (antiga) localStorage.setItem(chave, antiga); else localStorage.removeItem(chave);
          }
          pintar('A foto não foi enviada. Bata de novo.', true);
        });
      } catch (err) {
        console.error('Falha ao preparar a foto:', err);
        pintar('Não deu para usar esta foto. Bata de novo.', true);
      }
      botao.disabled = false;
    });
  }

  // O titulo acompanha a troca de motorista ou de placa feita no painel.
  function rotuloAtual() {
    return document.querySelector('header h1').textContent.trim();
  }

  function ondeEstou() {
    return new Promise(ok => {
      if (!navigator.geolocation) { ok({}); return; }
      setTimeout(() => ok({}), 9000);  // ha' celular que nunca responde
      navigator.geolocation.getCurrentPosition(
        pos => ok({ lat: pos.coords.latitude, lon: pos.coords.longitude, precisao_m: Math.round(pos.coords.accuracy) }),
        () => ok({}), { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 });
    });
  }

  // Reduz a foto e escreve nela situacao, cliente, data, hora e localizacao.
  async function prepararImagem(arquivo, p, agora, local, situacao) {
    const img = new Image();
    img.src = URL.createObjectURL(arquivo);
    try { await img.decode(); } finally { URL.revokeObjectURL(img.src); }
    const linhas = [SITUACOES_FOTO[situacao], p.codigo + ' - ' + p.cliente,
      agora.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) + ' · ' + rotuloAtual(),
      local.lat === undefined ? 'Localização não informada pelo celular'
        : 'Local: ' + local.lat.toFixed(5) + ', ' + local.lon.toFixed(5) + ' (margem de ' + local.precisao_m + ' m)'];
    for (const [lado, qualidade] of [[1280, 0.75], [1280, 0.55], [960, 0.5], [640, 0.5]]) {
      const escala = Math.min(1, lado / Math.max(img.naturalWidth, img.naturalHeight));
      const tela = document.createElement('canvas');
      tela.width = Math.round(img.naturalWidth * escala);
      tela.height = Math.round(img.naturalHeight * escala);
      const c = tela.getContext('2d');
      c.drawImage(img, 0, 0, tela.width, tela.height);
      const letra = Math.max(12, Math.round(tela.width / 38));
      const faixa = letra * 1.4 * linhas.length + letra * 0.8;
      c.fillStyle = 'rgba(0,0,0,.65)';
      c.fillRect(0, tela.height - faixa, tela.width, faixa);
      c.fillStyle = '#fff';
      c.font = '600 ' + letra + 'px system-ui, sans-serif';
      c.textBaseline = 'top';
      linhas.forEach((t, i) => c.fillText(t, letra * 0.7,
        tela.height - faixa + letra * (0.6 + 1.4 * i), tela.width - letra * 1.4));
      const blob = await new Promise(ok => tela.toBlob(ok, 'image/jpeg', qualidade));
      if (blob && blob.size <= 700000) return new Uint8Array(await blob.arrayBuffer());  // o banco aceita ate' 1 MB
    }
    throw new Error('foto grande demais');
  }

  // Conteudo: 4 bytes com o tamanho dos dados, os dados em JSON e o JPEG.
  async function cifrar(publica, dados, jpeg) {
    const json = new TextEncoder().encode(JSON.stringify(dados));
    const claro = new Uint8Array(4 + json.length + jpeg.length);
    new DataView(claro.buffer).setUint32(0, json.length);
    claro.set(json, 4);
    claro.set(jpeg, 4 + json.length);
    const aes = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, true, ['encrypt']);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const conteudo = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, aes, claro);
    const segredo = await crypto.subtle.encrypt({ name: 'RSA-OAEP' }, publica, await crypto.subtle.exportKey('raw', aes));
    const bytes = b => firebase.firestore.Blob.fromUint8Array(new Uint8Array(b));
    return { tipo: 'foto', segredo: bytes(segredo), iv: bytes(iv), conteudo: bytes(conteudo) };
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

  if (instalado) return;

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
