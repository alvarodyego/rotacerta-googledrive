// Parte de "aplicativo" das telas do motorista: instalar, abrir sem internet
// e trocar a rota aberta quando sai uma nova. O visual esta' em app.css.
(function () {
  const RAIZ = new URL('./', document.currentScript.src);
  // Pasta da revenda aberta: '' em Araguaina (ver revendas.py).
  const PASTA = (location.pathname.slice(RAIZ.pathname.length).match(/^(guarai|araguatins)\//) || [''])[0];
  const lista = document.querySelector('.lista-rotas');
  const main = document.querySelector('main');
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

  if (instalado) document.documentElement.classList.add('instalado');

  // As rotas da lista ja' ficam no celular, para abrirem sem sinal (porta.js).
  if (naTelaInicial && lista && window.Porta) Porta.adiantar([...lista.querySelectorAll('a')].map(a => a.href));

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register(RAIZ + 'sw.js').catch(err => console.error('Sem modo offline:', err));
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
  let paradas = null;  // as paradas na tela, na ordem da rota (ver montarTela)
  const fichas = () => paradas || [...document.getElementById('listaParadas').children];
  const fichaDe = p => fichas()[paradasEfetivas.indexOf(p)];
  let repintarTela = () => {}, abrirFicha = () => {}, distanciaAte = null;
  if (lista) montarPesquisa();
  else {
    if (document.getElementById('listaParadas')) { montarTopo(); montarFiltroDaRota(); montarTela(); }
    mostrarCliente();
    if (window.mapaDaRota) mostrarPosicao();
    else addEventListener('mapa-pronto', mostrarPosicao, { once: true });
    if (window.mapaDaRota) montarFinalizacao();
    else addEventListener('mapa-pronto', montarFinalizacao, { once: true });
    montarFotos().catch(err => console.error('Foto do local indisponivel:', err));
  }

  // ---- visual da rota (modelo aprovado pela empresa em 01/01/2027) ----
  // A pagina gerada monta cada parada inteira; aqui a tela e' arrumada em volta
  // dela: a proxima parada em destaque e as outras em uma linha, que abre com um
  // toque. Os elementos sao os mesmos, so' mudam de lugar: marcar, ligar, avisar
  // e fotografar continuam sendo os da pagina. Vale tambem para dias antigos.
  function icone(qual) {
    return '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">' + {
      voltar: '<path d="M15 5l-7 7 7 7"/>', abrir: '<path d="M9 5l7 7-7 7"/>',
      lupa: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
      maps: '<path d="M20.5 3.5L3.5 10.6l7 2.9 2.9 7z"/>',
      fone: '<path d="M5 3.500h3.600l1.700 4.600-2.200 1.600a12.500 12.500 0 0 0 6.200 6.200l1.600-2.200 4.600 1.700V19a1.700 1.700 0 0 1-1.800 1.600A16.600 16.600 0 0 1 3.400 5.300 1.700 1.700 0 0 1 5 3.500z"/>',
      entregue: '<path d="M4.500 12.500l5 5 10-11"/>',
      devolucao: '<path d="M9 14.500L4 9.500l5-5"/><path d="M4 9.500h10a6 6 0 0 1 0 12h-3"/>',
      fechado: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7v5l3.400 2"/>',
      camera: '<path d="M4 8h3.500L9 5.500h6L16.500 8H20v11H4z"/><circle cx="12" cy="13" r="3.400"/>',
      aviso: '<path d="M4 5h16v11.500H10L5.500 20v-3.500H4z"/>',
      mira: '<circle cx="12" cy="12" r="6"/><path d="M12 2.500V6M12 18v3.500M2.500 12H6M18 12h3.500"/>'
    }[qual] + '</svg>';
  }

  function montarTopo() {
    const topo = document.querySelector('header'), h1 = topo.querySelector('h1'), sub = topo.querySelector('.sub');
    document.documentElement.classList.add('rota');
    const voltar = document.querySelector('.voltar');
    if (voltar) {
      voltar.innerHTML = icone('voltar');
      voltar.setAttribute('aria-label', 'Voltar para todas as rotas');
      topo.prepend(voltar);
    }
    // O h1 segue com "PLACA - Motorista N", que outras partes leem e trocam.
    const titulo = criar('div', 'titulo-rota'), placa = criar('b', ''), quem = criar('span', '');
    titulo.setAttribute('aria-hidden', 'true');
    titulo.append(placa, quem);
    h1.parentNode.classList.add('titulo-lido');
    h1.parentNode.after(titulo);
    const [antes, atualizado] = sub.textContent.split(/\s*·?\s*(?=Atualizado em)/);
    const revenda = (/^(.*?)\s*·?\s*Rota de/.exec(antes) || [])[1];
    const pintar = () => {
      const [p, ...resto] = h1.textContent.split(' - ');
      placa.textContent = p;
      quem.textContent = [revenda, resto.join(' - '), 'rota de ' + diaAberto.split('-').reverse().join('/')].filter(Boolean).join(' · ');
    };
    new MutationObserver(pintar).observe(h1, { childList: true, characterData: true, subtree: true });
    pintar();
    if (atualizado) document.querySelector('footer').prepend(criar('div', '', atualizado));
  }

  /* global DIA_BANCO, chavesDe, ICONE_WHATS, TEXTOS_AVISO */
  function montarTela() {
    const ol = document.getElementById('listaParadas'), raiz = document.documentElement;
    const NOMES = { entregue: 'Entregue', devolucao: 'Devolução', fechado: 'Voltar / Fechado' };
    const dia = typeof DIA_BANCO === 'undefined' ? diaAberto : DIA_BANCO;
    const horas = new Map();  // codigo -> hora em que foi marcada
    let bonito = t => t;
    let aba = 'faltam', atual = null, partes = null;

    const feita = p => ['entregue', 'devolucao'].includes(lerStatus(p.codigo));
    const seguinte = () => paradasEfetivas.find(p => !lerStatus(p.codigo)) ||
      paradasEfetivas.find(p => lerStatus(p.codigo) === 'fechado') || null;

    // Cliente, vendedor e supervisor ficam na mesma linha, antes e depois de
    // marcar (pedido da empresa em 01/01/2027). Este e' o aviso de antes.
    if (typeof TEXTOS_AVISO !== 'undefined') TEXTOS_AVISO[''] = ['entrega em aberto', 'AINDA NÃO ENTREGUE'];

    // WhatsApp do cliente com a mensagem da entrega pronta, conforme a marcacao;
    // quem envia e' a pessoa. Telefone fixo fica so' com o botao de ligar.
    // Os textos sao para o motorista mandar do local da entrega. O dia da rota e'
    // a data do pedido (pedidos_parser.py): a entrega costuma ser no dia seguinte.
    const TEXTO_CLIENTE = {
      '': feito => 'Estamos no local para entregar o seu pedido ' + feito + '. Por favor, peça para alguém receber a entrega.',
      entregue: feito => 'O seu pedido ' + feito + ' foi entregue. Obrigado pela preferência!',
      devolucao: feito => 'Estivemos no local, mas a entrega do seu pedido ' + feito + ' não foi concluída. Em caso de dúvida, fale com o seu vendedor.',
      fechado: feito => 'Estamos no local para entregar o seu pedido ' + feito + ' e não encontramos ninguém para receber. Por favor, avise por aqui se alguém pode receber agora ou o melhor horário para voltarmos.'
    };
    function whatsDoCliente(fone, p) {
      const numero = fone.getAttribute('href').replace(/\D/g, '');
      if (!/^55\d\d9\d{8}$/.test(numero)) return null;
      const a = criar('a', 'btn-whats');
      a.innerHTML = ICONE_WHATS + '<span></span>';
      a.href = 'https://wa.me/' + numero;
      a.target = '_blank';
      a.rel = 'noopener';
      a.setAttribute('aria-label', 'WhatsApp de ' + p.cliente + ', ' + numero.slice(2, 4) + ' ' + numero.slice(4, 9) + '-' + numero.slice(9));
      a.addEventListener('click', () => {
        const h = new Date().getHours();
        const feito = 'feito no dia ' + diaAberto.split('-').reverse().join('/');
        const notas = Object.values(p.notas || {}).flat();
        a.href = 'https://wa.me/' + numero + '?text=' + encodeURIComponent(
          (h < 12 ? 'Bom dia' : h < 18 ? 'Boa tarde' : 'Boa noite') + '! Aqui é da *Distribuidora OG*, revendedor autorizado Heineken.\n\n' +
          TEXTO_CLIENTE[lerStatus(p.codigo) || ''](feito) + '\n\n' +
          'Cliente: ' + bonito(p.cliente) + (notas.length ? '\n' + (notas.length > 1 ? 'Notas fiscais: ' : 'Nota fiscal: ') + notas.join(', ') : ''));
      });
      return a;
    }

    // ---- uma parada ----
    function arrumar(li, p) {
      const info = li.querySelector('.info'), q = s => li.querySelector(s);
      const linha = criar('button', 'linha-parada');
      linha.type = 'button';
      const nome = criar('b', ''), resumo = criar('small', ''), meio = criar('span', 'meio'), situacao = criar('em', '');
      meio.append(nome, resumo);
      linha.append(q('.num'), meio, situacao);
      linha.insertAdjacentHTML('beforeend', icone('abrir'));
      li.prepend(linha);

      const vendedores = Object.keys(p.vendedores || {});
      const pedido = String(p.pedido).split(' / ').map(n => parseInt(n, 10)).join(' e ');
      // Igual a pedidosENotas do acesso.js, que pode carregar depois desta tela.
      const notas = Object.entries(p.notas || {}).sort().map(([n, nfs]) =>
        'Pedido ' + parseInt(n, 10) + ', ' + (nfs.length ? 'NF ' + nfs.join(' e ') : 'sem nota')).join(' · ');
      q('.codigo').textContent = (notas || 'Pedido ' + pedido) + (vendedores.length ? ' · Vendedor ' + vendedores.join(' e ') : '') + ' · cliente ' + p.codigo;
      if (p.lat !== null) q('.meta').classList.add('dispensavel');

      const aviso = q('.mensagem-admin');
      if (aviso) {
        const texto = criar('div', '');
        texto.append(criar('b', '', 'Aviso do escritório'), p.mensagem);
        aviso.innerHTML = icone('aviso');
        aviso.append(texto);
      }

      const acoes = criar('div', 'acoes'), maps = q('.btn-maps'), fones = [...li.querySelectorAll('.btn-telefone')];
      if (maps) { maps.innerHTML = icone('maps') + (p.lat !== null ? 'Abrir no Maps' : 'Procurar no Maps'); acoes.append(maps); }
      fones.forEach(a => {
        a.innerHTML = icone('fone') + (fones.length > 1 ? a.textContent.replace(/^[^)]*\)\s*/, '') : 'Ligar');
        acoes.append(a);
      });
      acoes.classList.add('fones-' + Math.min(fones.length, 2));
      q('.status-botoes').before(acoes);
      li.querySelectorAll('.status-btn').forEach(b => { b.innerHTML = icone(b.dataset.status) + '<span>' + NOMES[b.dataset.status] + '</span>'; });

      const avisar = q('.avisar-vendedor');
      if (avisar) {
        const clientes = fones.map(a => whatsDoCliente(a, p)).filter(Boolean);
        clientes.forEach((a, i) => { a.lastChild.textContent = 'Cliente' + (clientes.length > 1 ? ' ' + (i + 1) : ''); });
        avisar.prepend(...clientes);
        if (avisar.children.length) avisar.prepend(criar('p', '', 'Avisar pelo WhatsApp'));
      }

      linha.addEventListener('click', () => { if (li !== fichaAtual()) abrir(li, !li.classList.contains('aberta')); });
      q('.status-botoes').addEventListener('click', () => {
        if (lerStatus(p.codigo)) horas.set(p.codigo, new Date()); else horas.delete(p.codigo);
        repintar();
      });
      // Fica onde esta' ate' a pessoa seguir adiante: a foto e o aviso ao vendedor
      // so' aparecem depois de marcar. Na captura, antes de o botao marcar.
      q('.status-botoes').addEventListener('click', e => { if (e.target.closest('.status-btn')) li.dataset.fica = 'sim'; }, true);
      li.repintar = () => {
        const s = lerStatus(p.codigo), hora = horas.get(p.codigo);
        nome.textContent = bonito(p.cliente);
        const partesDoEndereco = String(p.endereco || '').split(' - ').filter(x => !/^CEP\b/i.test(x));
        resumo.textContent = s ? (hora ? 'Marcado às ' + hora.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : 'Marcado')
          : p.mensagem ? 'Aviso: ' + p.mensagem : p.lat === null ? 'Sem localização no mapa' : bonito(partesDoEndereco.slice(0, 2).join(', '));
        resumo.className = !s && p.mensagem ? 'com-aviso' : '';
        q('.endereco').textContent = bonito(partesDoEndereco.join(', '));
        situacao.textContent = s ? NOMES[s] : '';
        situacao.className = s;
        linha.setAttribute('aria-expanded', String(li.classList.contains('aberta') || li === fichaAtual()));
      };
    }

    const fichaAtual = () => atual && !raiz.classList.contains('pesquisando') ? fichaDe(atual) : null;
    function abrir(li, sim) {
      li.classList.toggle('aberta', sim);
      if (!sim) delete li.dataset.fica;
      repintar();
    }

    // ---- a tela toda ----
    function repintar() {
      if (!paradas) return;
      const total = paradasEfetivas.length, conta = s => paradasEfetivas.filter(p => lerStatus(p.codigo) === s).length;
      const prontas = conta('entregue') + conta('devolucao'), faltam = total - prontas;
      partes.feitas.textContent = prontas + ' de ' + total + (total === 1 ? ' parada feita' : ' paradas feitas');
      // Pedido da empresa (01/01/2027): situacao da rota no lugar de "tudo feito"; quantas faltam esta' na aba.
      partes.faltam.textContent = raiz.classList.contains('finalizada') ? 'Finalizada' : 'Aberta';
      partes.andamento.replaceChildren(...Object.keys(NOMES).filter(conta).map(s => {
        const i = criar('i', s);
        i.style.width = conta(s) / total * 100 + '%';
        return i;
      }));

      // A parada do cartao so' muda quando a pessoa pede, para dar tempo de
      // avisar o vendedor, fotografar ou corrigir um toque errado.
      if (raiz.classList.contains('finalizada')) atual = null;
      else if (!atual || !fichaDe(atual).dataset.fica) atual = seguinte();
      const ficha = fichaAtual(), marcada = ficha && lerStatus(atual.codigo) && ficha.dataset.fica;
      if (ficha && ficha.parentNode !== partes.proxima) partes.proxima.replaceChildren(ficha);
      paradas.forEach((li, i) => {
        if (li !== ficha && li.parentNode !== ol) li.remove();
        if (li !== ficha && !li.parentNode) {
          // Volta para o lugar dela na ordem da rota.
          const depois = paradas.slice(i + 1).find(x => x.parentNode === ol);
          ol.insertBefore(li, depois || null);
        }
        const ehFeita = feita(paradasEfetivas[i]);
        li.hidden = li !== ficha && !raiz.classList.contains('pesquisando') && !li.dataset.fica && ehFeita !== (aba === 'feitas');
        li.repintar();
      });
      partes.cartao.hidden = !ficha;
      if (ficha) {
        const s = lerStatus(atual.codigo), outra = seguinte();
        partes.titulo.textContent = marcada ? 'Marcado: ' + NOMES[s] : s === 'fechado' ? 'Voltar neste cliente' : 'Próxima parada';
        partes.cartao.className = 'proxima ' + (marcada ? s : '');
        const m = distanciaAte && atual.lat !== null ? distanciaAte(atual) : null;
        const km = v => v.toFixed(1).replace('.', ',') + ' km';
        partes.distancia.textContent = m !== null ? 'a ' + (m < 1000 ? Math.max(10, Math.round(m / 10) * 10) + ' m' : km(m / 1000)) + ' em linha reta'
          : atual.lat !== null && Number.isFinite(atual.dist_anterior_km) ? km(atual.dist_anterior_km) + (atual.seq === 1 ? ' da saída' : ' da anterior') : '';
        partes.seguir.hidden = !marcada || outra === atual || !outra;
      }
      partes.abas.forEach(b => {
        const sim = b.dataset.aba === aba;
        b.setAttribute('aria-selected', String(sim));
        b.textContent = b.dataset.aba === 'feitas' ? 'Feitas ' + prontas : 'Faltam ' + faltam;
      });
      const naLista = [...ol.children].some(li => !li.hidden);
      partes.vazio.hidden = naLista || raiz.classList.contains('pesquisando');
      partes.vazio.textContent = aba === 'feitas' ? 'Nenhuma parada feita ainda.' : ficha ? 'Só falta a parada de cima.' : raiz.classList.contains('finalizada') ? 'Nenhuma parada faltando.' : 'Nenhuma parada faltando. Confira e finalize a rota.';
    }

    function montar() {
      if (paradas || !ol.children.length) return;
      paradas = [...ol.children];
      const mapa = document.getElementById('mapa');

      // mapa
      const caixa = criar('div', 'mapa-caixa');
      mapa.before(caixa);
      caixa.append(mapa);
      const aoVivo = document.querySelector('.ao-vivo');
      if (aoVivo) caixa.after(aoVivo);
      const cheio = criar('button', 'mapa-botao', 'Tela cheia');
      cheio.type = 'button';
      const encher = sim => {
        raiz.classList.toggle('mapa-cheio', sim);
        cheio.textContent = sim ? 'Fechar o mapa' : 'Tela cheia';
        dispatchEvent(new Event('resize'));  // o mapa se redesenha no tamanho novo
      };
      cheio.addEventListener('click', () => encher(!raiz.classList.contains('mapa-cheio')));
      addEventListener('keydown', e => { if (e.key === 'Escape' && raiz.classList.contains('mapa-cheio')) encher(false); });
      caixa.append(cheio);

      // andamento, no topo
      const progresso = criar('div', 'progresso');
      partes = { feitas: criar('b', ''), faltam: criar('span', ''), andamento: criar('div', 'andamento'), cartao: criar('section', 'proxima'),
        titulo: criar('h2', ''), distancia: criar('span', ''), proxima: criar('ol', ''), seguir: criar('button', 'seguir', 'Ir para a próxima parada'),
        vazio: criar('p', 'lista-vazia') };
      progresso.append(partes.feitas, partes.faltam, partes.andamento);
      document.querySelector('header').append(progresso);

      // proxima parada
      const sobre = criar('div', 'sobre');
      sobre.append(partes.titulo, partes.distancia);
      partes.seguir.type = 'button';
      partes.seguir.addEventListener('click', () => {
        const li = fichaDe(atual);
        delete li.dataset.fica;
        li.classList.remove('aberta');
        repintar();
        partes.cartao.scrollIntoView({ block: 'nearest' });
      });
      partes.cartao.append(sobre, partes.proxima, partes.seguir);

      // Faltam e Feitas
      const abas = criar('div', 'abas');
      abas.setAttribute('role', 'tablist');
      partes.abas = ['faltam', 'feitas'].map(qual => {
        const b = criar('button', '');
        b.type = 'button';
        b.dataset.aba = qual;
        b.setAttribute('role', 'tab');
        b.addEventListener('click', () => mudarAba(qual));
        abas.append(b);
        return b;
      });
      ol.before(partes.cartao, abas);
      ol.after(partes.vazio);

      // distancias
      const NUMEROS = [[/^(Rota|Otimizada) \(/, 'Rota completa'], [/^Saída/, 'Até a 1ª parada'], [/^Última/, 'Volta à base']];
      document.querySelectorAll('.resumo > div').forEach(d => {
        const rotulo = d.querySelector('span'), achado = NUMEROS.find(([r]) => r.test(rotulo.textContent));
        if (!achado) { d.remove(); return; }
        rotulo.textContent = achado[1];
        const b = d.querySelector('b');
        b.textContent = parseFloat(b.textContent).toFixed(1).replace('.', ',') + ' km';
      });

      paradas.forEach((li, i) => arrumar(li, paradasEfetivas[i]));
      if (paradasEfetivas.every(feita)) aba = 'feitas';
      repintarTela = repintar;
      repintar();
      dispatchEvent(new Event('resize'));
      // A situacao tambem muda sozinha, com o que vem do banco.
      let antes = '';
      new MutationObserver(() => {
        const agora = paradasEfetivas.map(p => lerStatus(p.codigo)).join();
        if (agora !== antes) { antes = agora; repintar(); }
      }).observe(main, { subtree: true, attributes: true, attributeFilter: ['class'] });
      acessoPronto.then(() => { bonito = Acesso.bonito; repintar(); });
      if (typeof db !== 'undefined' && db) {
        db.collection('status_entregas').where('data', '==', dia).get().then(achados => {
          const marcas = new Map();
          achados.forEach(doc => marcas.set(doc.data().codigo, doc.data()));
          paradasEfetivas.forEach(p => {
            const m = (typeof chavesDe === 'undefined' ? [p.codigo] : chavesDe(p.codigo)).map(c => marcas.get(c)).find(Boolean);
            if (m && m.atualizado_em && m.atualizado_em.toDate && !horas.has(p.codigo)) horas.set(p.codigo, m.atualizado_em.toDate());
          });
          repintar();
        }).catch(err => console.warn('Hora das marcacoes:', err.message));
      }
    }

    function mudarAba(qual) {
      aba = qual;
      paradas.forEach(li => { if (li !== fichaAtual()) { delete li.dataset.fica; li.classList.remove('aberta'); } });
      repintar();
    }
    // Leva ate' uma parada, esteja no cartao, na outra aba ou fechada.
    abrirFicha = li => {
      if (paradas && li !== fichaAtual()) {
        mudarAba(feita(paradasEfetivas[paradas.indexOf(li)]) ? 'feitas' : 'faltam');
        abrir(li, true);
      }
      li.scrollIntoView({ block: 'start' });
    };
    addEventListener('mapa-pronto', montar);
    // Pagina ate' 29/12/2026 nao avisa: a lista aparecer ja' basta.
    new MutationObserver(montar).observe(ol, { childList: true });
    montar();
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
    caixa.hidden = true;
    const lupa = criar('button', 'no-topo');
    lupa.type = 'button';
    lupa.innerHTML = icone('lupa');
    lupa.setAttribute('aria-label', 'Pesquisar cliente nesta rota');
    lupa.setAttribute('aria-expanded', 'false');
    document.querySelector('.titulo-rota').after(lupa);
    lupa.addEventListener('click', () => {
      caixa.hidden = !caixa.hidden;
      lupa.setAttribute('aria-expanded', String(!caixa.hidden));
      if (!caixa.hidden) { scrollTo(0, 0); campo.focus(); }
      else if (campo.value) { campo.value = ''; campo.dispatchEvent(new Event('input')); }
    });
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
      repintarTela();
      if (!palavras.length) dispatchEvent(new Event('resize'));  // o mapa se redesenha
    });
    campo.addEventListener('keydown', e => { if (e.key === 'Enter') campo.blur(); });
  }

  // Procura em todas as rotas da lista aberta, pelas proprias paginas das
  // rotas (que ja' ficam guardadas no celular, entao funciona sem internet).
  function montarPesquisa() {
    const abrir = criar('button', 'campo-pesquisa');
    abrir.type = 'button';
    abrir.innerHTML = LUPA + '<span>Pesquisar cliente, pedido ou nota</span>';
    document.querySelector('header').after(abrir);

    const tela = criar('dialog', 'pesquisa');
    const topo = criar('div', 'pesquisa-topo');
    const campo = criar('input', '');
    campo.type = 'search';
    campo.placeholder = 'Nome, código, pedido ou nota';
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
    // rotas-outra: as das outras revendas, que so' a gestao junta (acesso.js).
    const itens = () => [...document.querySelectorAll('.lista-rotas li:not(.de-outro), .rotas-outra li')];
    let carregados = 0;
    async function carregar() {
      falhas = 0;
      carregados = itens().length;
      const partes = await Promise.all(itens().map(async li => {
        const a = li.querySelector('a');
        try {
          const r = await fetch(a.href);
          if (!r.ok) throw new Error(r.status);
          const paradas = JSON.parse((await r.text()).match(/const PARADAS = (\[.*\]);/)[1]);
          const rota = (li.dataset.revenda ? li.dataset.revenda + ' · ' : '') + a.querySelector('.placa').textContent + ' · ' + a.querySelector('.nome').firstChild.textContent;
          return paradas.map(p => ({ li, p, rota, href: a.href,
            texto: limpar([p.cliente, p.codigo, p.pedido, p.endereco, ...Object.values(p.notas || {}).flat()].join(' ')) }));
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
      const visiveis = clientes.filter(c => c.li.style.display !== 'none' && !c.li.classList.contains('de-outro'));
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
      if (!clientes || falhas || itens().length !== carregados) carregar();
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
        abrirFicha(parada);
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

    const botao = criar('button', 'mapa-botao btn-posicao');
    botao.type = 'button';
    botao.innerHTML = icone('mira');
    botao.disabled = true;
    const situacao = criar('p', 'posicao-situacao');
    situacao.setAttribute('role', 'status');
    document.querySelector('.mapa-caixa').append(botao);
    document.querySelector('.abas').before(situacao);

    let ponto = null, margem = null, ultima = null, momento = 0;
    let escuta = null, seguindo = false, erro = '';

    function pintar() {
      const velha = !ultima || Date.now() - momento > VELHA_MS;
      const aproximada = ultima && ultima.accuracy > APROXIMADA_M;
      distanciaAte = velha || aproximada ? null : p => mapa.distance([ultima.latitude, ultima.longitude], [p.lat, p.lon]);
      repintarTela();
      situacao.textContent = erro || (!ultima ? ''
        // Pode ser falta de sinal ou so' o caminhao parado: diz apenas a hora.
        : velha ? 'Última posição recebida às ' +
          new Date(momento).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) + '.'
        : aproximada ? 'Posição aproximada. Ligue o GPS do celular para ver o lugar certo.' : '');
      if (ponto) ponto.getElement().classList.toggle('velha', velha);
      botao.disabled = !ultima;
      botao.setAttribute('aria-pressed', String(seguindo));
      botao.setAttribute('aria-label', seguindo ? 'Ver a rota inteira' : 'Seguir minha posição');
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
    document.addEventListener('visibilitychange', ligarOuDesligar);
    setInterval(pintar, 15000);
    ligarOuDesligar();
  }

  // ---- finalizar a rota ----
  // Fecha sozinha quando tudo vira Entregue ou Devolucao, com um tempo para
  // desfazer o toque errado; com alguma parada em "Voltar depois / Fechado",
  // so' pelo botao. Um documento por rota e dia em rotas_finalizadas, que o
  // painel le e pode reabrir (reaberta_em). Os campos sao conferidos pelas
  // regras do banco: mudou aqui, mude la' tambem.
  /* global veiculoAtual, motoristaAtual, PAGINA */
  function montarFinalizacao() {
    if (typeof db === 'undefined' || !db || typeof DIA_BANCO === 'undefined') return;
    // Pagina antiga nao guarda o envio feito sem internet (ver montarFotos).
    if (![...document.scripts].some(s => s.textContent.includes('enablePersistence'))) return;
    const ref = db.collection('rotas_finalizadas').doc(DIA_BANCO + '_' + ROTA_ID);
    const ESPERA_S = 15;
    // Hora em que a ultima parada foi marcada: se o aplicativo for fechado
    // durante a espera, a rota finaliza na proxima abertura, com essa hora.
    const PENDENTE = 'fim_pendente_' + DIA_BANCO + '_' + ROTA_ID;
    let fim = null, esperando = false, relogio = null, resta = 0;

    const caixa = criar('section', 'finalizar');
    const aviso = criar('p', 'finalizar-aviso');
    aviso.setAttribute('role', 'status');
    const abrir = criar('button', 'btn-finalizar', 'Finalizar rota');
    abrir.type = 'button';
    caixa.append(abrir, aviso);
    caixa.append(criar('p', 'finalizar-ajuda', 'O sistema pede confirmação antes de finalizar.'));
    main.append(caixa);
    const faixa = criar('p', 'rota-finalizada');
    faixa.setAttribute('role', 'status');
    faixa.hidden = true;
    document.querySelector('header').after(faixa);
    const contagem = criar('div', 'contagem-fim');
    contagem.hidden = true;
    const textoContagem = criar('p', '');
    textoContagem.setAttribute('role', 'status');
    const segundos = criar('b', '');
    const desfazer = criar('button', '', 'Ainda não');
    desfazer.type = 'button';
    contagem.append(textoContagem, segundos, desfazer);
    document.body.append(contagem);

    const tela = criar('dialog', 'confirmar-fim');
    const titulo = criar('h2', '');
    titulo.id = 'fimTitulo';
    tela.setAttribute('aria-labelledby', titulo.id);
    const corpo = criar('div', '');
    const voltar = criar('button', 'fim-voltar');
    voltar.type = 'button';
    const confirmar = criar('button', 'fim-confirmar', 'Sim, finalizar a rota');
    confirmar.type = 'button';
    tela.append(titulo, corpo, voltar, confirmar);
    document.body.append(tela);

    const hora = iso => new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
    const contar = situacao => paradasEfetivas.filter(p => lerStatus(p.codigo) === situacao).length;
    let faltaUma = null;

    function pintar() {
      const fechada = !!fim;
      document.documentElement.classList.toggle('finalizada', fechada);
      fichas().forEach(li => li.querySelectorAll('.status-btn').forEach(b => { b.disabled = fechada; }));
      repintarTela();
      abrir.hidden = fechada;
      faixa.hidden = !fechada;
      if (!fechada) return;
      aviso.textContent = '';
      // So' isto, por pedido da empresa (01/01/2027). Sem internet a gestao ainda
      // nao recebeu, e o motorista precisa saber.
      faixa.textContent = 'Rota finalizada às ' + hora(fim.marcada_em) + (esperando ? ' (será enviada quando houver internet)' : '');
    }

    abrir.addEventListener('click', () => {
      const faltam = paradasEfetivas.filter(p => !lerStatus(p.codigo));
      faltaUma = faltam[0] || null;
      corpo.textContent = '';
      confirmar.hidden = !!faltaUma;
      if (faltaUma) {
        titulo.textContent = 'Falta marcar ' + faltam.length + (faltam.length === 1 ? ' parada' : ' paradas');
        const itens = criar('ul', '');
        faltam.slice(0, 5).forEach(p => itens.append(criar('li', '', p.seq + '. ' + p.cliente)));
        if (faltam.length > 5) itens.append(criar('li', '', 'e mais ' + (faltam.length - 5)));
        corpo.append(criar('p', '', 'Marque Entregue, Devolução ou Voltar depois / Fechado em cada uma para poder finalizar.'), itens);
        voltar.textContent = 'Ir para a parada ' + faltaUma.seq;
      } else {
        titulo.textContent = 'Finalizar esta rota?';
        const itens = criar('ul', '');
        [['Entregues', 'entregue'], ['Devoluções', 'devolucao'], ['Voltar depois / Fechado', 'fechado']]
          .forEach(([nome, s]) => itens.append(criar('li', '', nome + ': ' + contar(s))));
        corpo.append(criar('p', '', rotuloAtual()), itens,
          criar('p', '', 'Depois de finalizar, as marcações ficam travadas e a gestão é avisada de que o caminhão terminou a rota.'));
        voltar.textContent = 'Não, continuar na rota';
      }
      tela.showModal();
      voltar.focus();
    });
    voltar.addEventListener('click', () => {
      tela.close();
      if (!faltaUma) return;
      abrirFicha(fichaDe(faltaUma));
    });

    function finalizar(automatica, quando) {
      if (fim) return;  // dois toques seguidos
      ref.set({
        data: DIA_BANCO, rota: ROTA_ID, pagina: PAGINA, rotulo: rotuloAtual(),
        placa: veiculoAtual || '', motorista: String(motoristaAtual || ''),
        entregues: contar('entregue'), devolucoes: contar('devolucao'), fechados: contar('fechado'),
        // Sem internet, a hora do servidor seria a da chegada, nao a do toque.
        automatica, marcada_em: quando,
        finalizada_em: firebase.firestore.FieldValue.serverTimestamp()
      }).catch(err => {
        console.error('Falha ao finalizar a rota:', err);
        aviso.textContent = 'A rota não foi finalizada. Tente de novo ou avise o controlador.';
      });
    }

    confirmar.addEventListener('click', () => {
      tela.close();
      pararContagem();
      finalizar(false, new Date().toISOString());
    });

    // ---- sozinha ----
    const tudoEntregue = () => paradasEfetivas.length > 0 &&
      paradasEfetivas.every(p => ['entregue', 'devolucao'].includes(lerStatus(p.codigo)));

    function pararContagem() {
      clearInterval(relogio);
      relogio = null;
      contagem.hidden = true;
      localStorage.removeItem(PENDENTE);
    }

    function contarParaFinalizar() {
      localStorage.setItem(PENDENTE, new Date().toISOString());
      const limite = Date.now() + ESPERA_S * 1000;  // o relogio atrasa com a tela apagada
      textoContagem.textContent = 'Todas as paradas marcadas. A rota vai ser finalizada.';
      const passo = () => {
        resta = Math.ceil((limite - Date.now()) / 1000);
        segundos.textContent = Math.max(resta, 0) + ' s';
        if (resta > 0) return;
        const quando = localStorage.getItem(PENDENTE) || new Date().toISOString();
        pararContagem();
        if (tela.open) tela.close();
        finalizar(true, quando);
      };
      clearInterval(relogio);
      relogio = setInterval(passo, 500);
      contagem.hidden = false;
      passo();
    }

    desfazer.addEventListener('click', pararContagem);
    main.addEventListener('click', e => {
      if (!e.target.closest('.status-btn') || fim) return;
      // Depois do botao da parada gravar a marcacao.
      setTimeout(() => { if (tudoEntregue()) contarParaFinalizar(); else pararContagem(); });
    });

    // Vale tambem para outro aparelho com a mesma rota e para a reabertura.
    let primeira = true;
    ref.onSnapshot({ includeMetadataChanges: true }, doc => {
      const d = doc.exists ? doc.data() : null;
      fim = d && !d.reaberta_em && Date.parse(d.marcada_em) ? d : null;
      esperando = doc.metadata.hasPendingWrites;
      if (fim) pararContagem();
      pintar();
      if (!primeira) return;
      primeira = false;
      const parou = localStorage.getItem(PENDENTE);
      if (!parou || fim) return;
      localStorage.removeItem(PENDENTE);
      if (tudoEntregue()) finalizar(true, parou);
    }, err => console.error('Falha ao acompanhar o fim da rota:', err));
    pintar();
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
    const montar = () => fichas().forEach((li, i) => {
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
      botao.innerHTML = icone('camera') + (situacao ? 'Bater outra foto' : 'Bater foto do local');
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
