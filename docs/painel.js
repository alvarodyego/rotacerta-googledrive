// Visual dos paineis (modelo aprovado pela empresa em 01/01/2027). A pagina
// gerada continua montando os dados, as gravacoes e os avisos; aqui so' se
// arruma a tela: resumo do dia, botoes, uma linha por rota e, na linha aberta,
// o que a pagina ja' trazia. Por ficar fora das paginas, vale tambem para os
// dias antigos. Quem carrega e' acesso.js. O visual esta' em visual.css.
(function () {
  const pronto = f => { if (document.readyState === 'loading') addEventListener('DOMContentLoaded', f); else f(); };
  pronto(montar);

  function montar() {
    const mapa = document.getElementById('detalhesMapaGeral');
    const acompanha = document.getElementById('painel');      // controlador e vendas
    const ajusta = document.getElementById('listaAjustes');   // ADM Geral e analista
    const lista = acompanha || ajusta;
    if (!mapa || !lista) return;
    /* global ROTAS, ROTAS_HOJE, DATA_ISO, DIA_BANCO, db, ajusteCarregado */
    const rotas = typeof ROTAS === 'undefined' ? ROTAS_HOJE : ROTAS;
    const { icone, bonito } = Acesso;
    const largo = matchMedia('(min-width: 1280px)');
    const id = q => document.getElementById(q);

    function el(tag, classe, ...filhos) {
      const e = document.createElement(tag);
      if (classe) e.className = classe;
      e.append(...filhos);
      return e;
    }
    function botao(classe, desenho, texto, acao) {
      const b = el('button', classe);
      b.type = 'button';
      b.innerHTML = icone(desenho);
      b.append(texto);
      b.addEventListener('click', acao);
      return b;
    }

    // ---- partes da tela ----
    const caixa = el('div', 'conteudo');
    const resumo = el('section', 'cartao-resumo');
    resumo.setAttribute('aria-label', 'Resumo do dia');
    const ferramentas = el('div', 'ferramentas');
    const palco = el('div', 'palco' + (acompanha ? ' ao-lado' : ''));
    const principal = document.querySelector('main');
    mapa.before(caixa);
    caixa.append(resumo);
    if (id('duasCargas')) caixa.append(id('duasCargas'));
    caixa.append(ferramentas, el('h2', 'rotas-titulo', 'Rotas do dia'));
    if (id('exclusaoMsg')) caixa.append(id('exclusaoMsg'));
    document.querySelectorAll('.secao-titulo').forEach(t => t.remove());
    lista.classList.add('rotas-do-dia');
    if (acompanha) { principal.before(caixa); palco.append(principal, mapa); caixa.append(palco); }
    else { palco.append(mapa, lista); caixa.append(palco); principal.append(caixa); }
    if (id('statusConexao')) caixa.append(id('statusConexao'));

    // ---- botoes ----
    const apertado = (b, sim) => b.setAttribute('aria-pressed', String(sim));
    const verMapa = botao(acompanha ? 'so-sem-lado' : '', 'mapa', 'Mapa', () => {
      mapa.open = !mapa.open;
      if (mapa.open) mapa.scrollIntoView({ block: 'center' });
    });
    mapa.addEventListener('toggle', () => { apertado(verMapa, mapa.open); if (!mapa.open) encher(false); });
    apertado(verMapa, false);
    ferramentas.append(verMapa);

    const cheio = el('button', 'mapa-botao', 'Tela cheia');
    cheio.type = 'button';
    const encher = sim => {
      document.documentElement.classList.toggle('mapa-cheio', sim);
      cheio.textContent = sim ? 'Fechar o mapa' : 'Tela cheia';
      dispatchEvent(new Event('resize'));  // o mapa se redesenha no tamanho novo
    };
    cheio.addEventListener('click', () => encher(!document.documentElement.classList.contains('mapa-cheio')));
    addEventListener('keydown', e => { if (e.key === 'Escape' && document.documentElement.classList.contains('mapa-cheio')) encher(false); });
    mapa.append(cheio);

    // Gavetas: uma por vez, sempre fechadas ao abrir a tela.
    const gavetas = [];
    function gaveta(b, janela) {
      const mostrar = sim => { janela.hidden = !sim; b.setAttribute('aria-expanded', String(sim)); };
      mostrar(false);
      gavetas.push(mostrar);
      b.addEventListener('click', () => { const abrir = janela.hidden; gavetas.forEach(g => g(false)); mostrar(abrir); });
      palco.before(janela);
      return mostrar;
    }

    // Caminhoes e relatorio: quem os cria e' caminhoes.js, que so' vai nos
    // paineis da gestao. Os botoes dele saem da tela e estes os chamam.
    const verCaminhoes = id('verCaminhoes');
    if (verCaminhoes) {
      const barra = verCaminhoes.parentNode;
      barra.hidden = true;
      barra.style.display = 'none';
      palco.before(barra);
      const aoVivo = document.querySelector('.ao-vivo');
      if (aoVivo) barra.after(aoVivo);
      const b = botao('', 'caminhao', 'Caminhões', () => verCaminhoes.click());
      apertado(b, false);
      addEventListener('caminhoes-lista', ev => {
        apertado(b, ev.detail);
        // O botao abriu o mapa; o segundo toque fecha os dois.
        if (!ev.detail && !(acompanha && largo.matches)) mapa.open = false;
      });
      ferramentas.append(b);
      const relatorio = id('exportarRelatorio');
      if (relatorio) {
        const dentro = el('section', 'janela');
        dentro.setAttribute('aria-label', 'Relatório dos motoristas');
        [...relatorio.lastElementChild.children].forEach(e => { e.removeAttribute('style'); dentro.append(e); });
        dentro.querySelector('a').className = 'baixar';
        relatorio.remove();
        const r = botao('', 'baixar', 'Relatório', () => {});
        gaveta(r, dentro);
        ferramentas.append(r);
      }
    }

    // Excluir rota fica em "Mais", e ainda atras de outro toque: nada disso
    // aparece de cara (pedido da empresa, 01/01/2027).
    const exclusao = id('gavetaExclusao');
    if (exclusao) {
      palco.before(exclusao);
      const mais = botao('', 'mais', 'Mais', () => {});
      const janela = el('section', 'janela mais');
      const mostrar = gaveta(mais, janela);
      const excluir = botao('', 'lista', 'Excluir ou recolocar rotas', () => {
        mostrar(false);
        exclusao.open = true;
        exclusao.scrollIntoView({ block: 'nearest' });
        exclusao.querySelector('summary').focus();
      });
      const total = id('totalExcluidas'), copia = el('span', 'gaveta-aviso');
      const contar = () => { copia.textContent = total ? total.textContent : ''; };
      if (total) new MutationObserver(contar).observe(total, { childList: true, characterData: true, subtree: true });
      contar();
      excluir.append(copia);
      janela.append(excluir);
      ferramentas.append(mais);
    }

    // ---- resumo do dia e linhas ----
    const situacao = { entregue: 'Entregues', devolucao: 'Devoluções', fechado: 'Voltar' };
    function andamento(c) {
      const barra = el('span', 'andamento');
      Object.keys(situacao).forEach(s => {
        if (!c[s]) return;
        const i = el('i', s);
        i.style.width = c[s] / c.total * 100 + '%';
        barra.append(i);
      });
      return barra;
    }

    const semFim = DATA_ISO < '2026-12-30';
    // O supervisor de vendas so' acompanha as entregas: nada de caminhao, nem
    // posicao nem situacao (decisao da empresa, 01/01/2027).
    const soEntregas = /\/vendas(\.html)?$/.test(location.pathname);
    document.documentElement.classList.toggle('so-entregas', soEntregas);
    const linhas = new Map();  // id da rota -> { card, placa, fim, conta }
    function pintarResumo() {
      const soma = { entregue: 0, devolucao: 0, fechado: 0, total: 0 }, caminhoes = new Map();
      linhas.forEach(l => {
        if (l.card.style.display === 'none' || l.fora) return;
        Object.keys(soma).forEach(k => { soma[k] += l.conta[k]; });
        if (l.placa) caminhoes.set(l.placa, (caminhoes.get(l.placa) ?? true) && !!l.fim);
      });
      const feitas = soma.entregue + soma.devolucao;
      // Disponivel quando TODAS as rotas do caminhao no dia terminaram.
      const livres = [...caminhoes.values()].filter(Boolean).length, naRua = caminhoes.size - livres;
      const numeros = el('div', 'numeros');
      const numero = (classe, n, nome) => numeros.append(el('div', classe, el('b', '', String(n)), nome));
      Object.entries(situacao).forEach(([s, nome]) => numero(s, soma[s], nome));
      numero('', soma.total - feitas - soma.fechado, 'Pendentes');
      if (!semFim && !soEntregas) {
        numero('so-computador', naRua, 'Em rota');
        numero('so-computador', livres, livres === 1 ? 'Disponível' : 'Disponíveis');
      }
      const andou = andamento(soma);
      resumo.replaceChildren(
        el('div', '', el('p', '', el('b', '', String(feitas)), ' de ' + soma.total + ' paradas feitas'), andou), numeros, semFim || soEntregas ? '' :
        el('p', 'so-celular dos-caminhoes', 'Caminhões: ' + naRua + ' em rota, ' + livres + (livres === 1 ? ' disponível' : ' disponíveis')));
    }

    // O botao Finalizar rota existe desde 30/12/2026: antes disso nao ha' o que dizer.
    const antiga = Date.now() - Date.parse(DATA_ISO) > 5 * 864e5;
    function dizerAgora(onde, l) {
      if (soEntregas && !l.fora) {
        const faltam = l.conta.total - l.conta.entregue - l.conta.devolucao;
        onde.className = 'agora ' + (faltam ? '' : 'livre');
        onde.textContent = faltam ? (faltam === 1 ? 'Falta 1 entrega' : 'Faltam ' + faltam + ' entregas') : 'Todas concluídas';
        return;
      }
      const viva = (window.situacaoDosCaminhoes || new Map()).get(l.placa.replace(/\W/g, ''));
      const [classe, texto] = l.fora ? ['fora', 'Excluída'] : l.fim ? ['livre', 'Disponível, ' + l.fim] : viva ||
        ['', semFim ? '' : antiga ? 'Não finalizada' : l.conta.entregue + l.conta.devolucao + l.conta.fechado ? 'Em rota' : 'Nada marcado ainda'];
      onde.className = 'agora ' + classe;
      onde.textContent = texto;
      onde.classList.toggle('sem-texto', !onde.textContent);
      if (l.ajustada) onde.append(el('span', 'etiqueta', 'ajustada'));
    }
    addEventListener('caminhoes-ao-vivo', () => linhas.forEach(l => dizerAgora(l.card.querySelector('.agora'), l)));

    // O conteudo da linha, igual nos quatro paineis.
    function encherLinha(linha, l, quem) {
      const feitas = l.conta.entregue + l.conta.devolucao, agora = el('span');
      dizerAgora(agora, l);
      linha.replaceChildren(el('span', 'placa', l.placa || 'Sem placa'), el('span', 'quem-dirige', quem),
        el('span', '', el('span', 'feitas', el('span', 'so-celular', quem + ' · '), feitas + ' de ' + l.conta.total + ' feitas'), andamento(l.conta)), agora);
      linha.insertAdjacentHTML('beforeend', icone('abrir'));
    }
    const separar = rotulo => { const [placa, ...resto] = rotulo.split(' - '); return [placa.trim(), resto.join(' - ').trim() || 'Sem motorista']; };

    // ---- controlador e vendas: a pagina refaz os cartoes a cada marcacao ----
    const abertas = new Set();
    // Pedido e nota fiscal embaixo do nome do cliente (pedido da empresa, 01/01/2027).
    function porNotas(onde, parada) {
      const texto = parada && Acesso.pedidosENotas ? Acesso.pedidosENotas(parada) : '';
      if (texto) onde.append(el('small', 'pedido-nota', texto));
    }

    /* global aplicarAjustePartadas, ultimosAjustes */
    function arrumarCartoes() {
      linhas.clear();
      lista.querySelectorAll('.painel-rota').forEach(card => {
        if (card.querySelector('.rota-linha')) return;
        const rota = card.dataset.rotaId, titulo = card.querySelector('h2'), fimEl = card.querySelector('.fim-rota');
        const [placa, quem] = separar(titulo.firstChild.textContent);
        const numero = s => parseInt(card.querySelector('.c-' + s + ' b').textContent, 10);
        const conta = { entregue: numero('entregue'), devolucao: numero('devolucao'), fechado: numero('fechado') };
        conta.total = conta.entregue + conta.devolucao + conta.fechado + numero('pendente');
        const l = { card, placa, conta, ajustada: !!titulo.querySelector('.tag-ajustada'),
          fim: fimEl && (/às (\d\d:\d\d)/.exec(fimEl.textContent) || [])[1] };
        linhas.set(rota, l);

        const detalhe = el('div', 'rota-detalhe'), topo = el('div', 'topo-detalhe'), troca = card.querySelector('.btn-troca');
        topo.append(card.querySelector('.painel-contagem'));
        if (troca) { troca.insertAdjacentHTML('afterbegin', icone('troca')); topo.append(troca); }
        detalhe.append(topo);
        if (fimEl) detalhe.append(fimEl);
        detalhe.append(card.querySelector('.painel-linhas'));
        // A pagina escreve as linhas nesta mesma ordem.
        const dados = rotas.find(r => r.id === rota);
        const efetivas = dados ? aplicarAjustePartadas(dados.paradas, ultimosAjustes[rota] || null) : [];
        detalhe.querySelectorAll('.painel-linha').forEach((p, i) => {
          porNotas(p.querySelector('.p-seq'), efetivas[i]);
          const nome = p.querySelector('.p-seq').firstChild, aviso = p.querySelector('.btn-aviso');
          nome.textContent = bonito(nome.textContent);
          if (!aviso) return;
          aviso.setAttribute('aria-label', aviso.textContent + ', ' + nome.textContent.trim());
          aviso.innerHTML = icone('aviso') + 'Aviso';
        });
        const linha = el('button', 'rota-linha');
        linha.type = 'button';
        encherLinha(linha, l, quem);
        const abrir = sim => {
          card.classList.toggle('aberta', sim);
          detalhe.hidden = !sim;
          linha.setAttribute('aria-expanded', String(sim));
          if (sim) abertas.add(rota); else abertas.delete(rota);
        };
        abrir(abertas.has(rota));
        linha.addEventListener('click', () => abrir(detalhe.hidden));
        card.append(linha, detalhe);
      });
      pintarResumo();
    }

    // ---- ADM Geral e analista: o formulario de ajuste abre na linha ----
    const dia = typeof DIA_BANCO === 'undefined' ? DATA_ISO : DIA_BANCO;
    const banco = { status_entregas: new Map(), ajustes_rotas: new Map(), rotas_finalizadas: new Map() };
    function pintarAjustes() {
      rotas.forEach(rota => {
        const card = lista.querySelector('.ajuste-rota[data-rota-id="' + rota.id + '"]');
        if (!card) return;
        const troca = banco.ajustes_rotas.get(rota.id) || {}, tirados = troca.removidos || [];
        const conta = { entregue: 0, devolucao: 0, fechado: 0, total: 0 };
        rota.paradas.filter(p => !tirados.includes(p.codigo)).forEach(p => {
          const m = banco.status_entregas.get(rota.id + '-' + p.codigo) || banco.status_entregas.get(p.codigo);
          conta.total++;
          if (m && m.status in conta) conta[m.status]++;
        });
        const fim = banco.rotas_finalizadas.get(rota.id), motorista = troca.motorista_numero || rota.motorista_numero;
        const l = { card, placa: troca.veiculo || rota.veiculo || '', conta,
          fora: banco.ajustes_rotas.has('excluida_' + (rota.exclusao || rota.pagina)),
          ajustada: !!(troca.motorista_numero || troca.veiculo || tirados.length || (troca.ordem || []).length || Object.values(troca.mensagens || {}).some(Boolean)),
          fim: fim && !fim.reaberta_em && Date.parse(fim.marcada_em)
            ? new Date(fim.marcada_em).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }) : '' };
        linhas.set(rota.id, l);
        const quem = motorista ? 'Motorista ' + motorista : 'Sem motorista';
        const linha = card.querySelector('summary');
        linha.classList.add('rota-linha');
        encherLinha(linha, l, quem);
        const corpo = card.querySelector('.ajuste-corpo') || montarAjuste(card, rota);
        corpo.querySelector('h3').textContent = 'Ajustar ' + (l.placa || 'rota');
        corpo.querySelector('.ajuste-quem').textContent = quem + ', ' + conta.total + (conta.total === 1 ? ' parada' : ' paradas');
      });
      pintarResumo();
    }

    function montarAjuste(card, rota) {
      const corpo = el('div', 'ajuste-corpo', el('h3'), el('p', 'ajuste-quem'));
      corpo.append(...[...card.children].filter(e => e.tagName !== 'SUMMARY'));
      card.append(corpo);
      const paradas = corpo.querySelector('.ajuste-paradas'), original = [...paradas.children];
      paradas.before(el('h4', '', 'Ordem das paradas'));
      corpo.querySelector('.ajuste-campo option').textContent = (rota.motorista_numero || 'Nenhum') + ' (original)';
      corpo.querySelectorAll('.ajuste-campo label')[1].textContent = 'Placa';
      const todas = () => [...paradas.children];
      const posicao = l => parseFloat(l.querySelector('.ap-pos').value);
      // A lista fica na ordem em que vai ser salva, numerada de 1 em diante.
      const numerar = () => todas().forEach((l, i) => { l.querySelector('.ap-pos').value = i + 1; });
      const irPara = (l, destino) => {
        const outras = todas().filter(x => x !== l);
        paradas.insertBefore(l, outras[Math.max(0, Math.min(destino, outras.length))] || null);
        numerar();
      };
      original.forEach(l => {
        const nome = l.querySelector('.ap-nome'), cliente = nome.firstChild.textContent.replace(/^\d+\.\s*/, '').trim();
        nome.firstChild.textContent = bonito(cliente) + ' ';
        porNotas(nome, rota.paradas.find(p => p.codigo === l.dataset.codigo));
        const pos = l.querySelector('.ap-pos'), mensagem = l.querySelector('.ap-mensagem'), tirar = l.querySelector('.ap-excluir');
        pos.setAttribute('aria-label', 'Posição de ' + cliente);
        pos.min = 1;
        pos.addEventListener('change', () => { if (pos.value) irPara(l, Math.round(posicao(l)) - 1); });
        const acao = (desenho, texto, f) => {
          const b = botao('ap-botao', desenho, '', f);
          b.setAttribute('aria-label', texto + ' ' + cliente);
          b.title = texto;
          nome.parentNode.insertBefore(b, mensagem);
          return b;
        };
        const mover = passo => ev => { irPara(l, todas().indexOf(l) + passo); ev.currentTarget.focus(); };
        acao('subir', 'Subir', mover(-1));
        acao('descer', 'Descer', mover(1));
        const aviso = acao('aviso', 'Aviso para', () => {
          l.classList.toggle('com-aviso');
          pintarBotoes();
          if (l.classList.contains('com-aviso')) mensagem.focus();
        });
        const sair = acao('tirar', 'Tirar da rota', () => { tirar.checked = !tirar.checked; tirar.dispatchEvent(new Event('change')); });
        sair.classList.add('tirar');
        const pintarBotoes = () => {
          aviso.setAttribute('aria-pressed', String(l.classList.contains('com-aviso') || !!mensagem.value));
          sair.setAttribute('aria-pressed', String(tirar.checked));
          sair.title = tirar.checked ? 'Devolver para a rota' : 'Tirar da rota';
        };
        tirar.addEventListener('change', pintarBotoes);
        l.pintarBotoes = pintarBotoes;
      });
      // Os ajustes salvos chegam do banco depois de a tela montar.
      let arrumado = false;
      const arrumar = () => {
        if (arrumado || typeof ajusteCarregado === 'undefined' || !ajusteCarregado[rota.id]) return;
        arrumado = true;
        paradas.append(...todas().sort((a, b) => posicao(a) - posicao(b)));
        numerar();
        todas().forEach(l => { l.classList.toggle('com-aviso', !!l.querySelector('.ap-mensagem').value); l.pintarBotoes(); });
      };
      const limpar = corpo.querySelector('.btn-limpar');
      limpar.textContent = 'Voltar ao original';
      // A pagina renumera pela ordem da tela: volta antes para a de origem.
      limpar.addEventListener('click', () => { paradas.append(...original); }, true);
      const estado = corpo.querySelector('.ajuste-status');
      new MutationObserver(() => todas().forEach(l => {
        if (!l.querySelector('.ap-mensagem').value) l.classList.remove('com-aviso');
        l.pintarBotoes();
      })).observe(estado, { childList: true });
      card.addEventListener('toggle', () => {
        if (!card.open) { if (!lista.querySelector('.ajuste-rota[open]')) lista.style.minHeight = ''; return; }
        lista.querySelectorAll('.ajuste-rota[open]').forEach(o => { if (o !== card) o.open = false; });
        arrumar();
        const espera = setInterval(() => { arrumar(); if (arrumado || !card.open) clearInterval(espera); }, 200);
        medir();
      });
      // No computador o ajuste flutua ao lado da lista, que precisa caber nele.
      const medir = () => { if (card.open) lista.style.minHeight = largo.matches ? corpo.offsetHeight + 'px' : ''; };
      new ResizeObserver(medir).observe(corpo);
      return corpo;
    }

    function dizerHora(texto) {
      const sub = document.querySelector('header .sub');
      const fixo = /somente acompanhamento/.test(sub.textContent) ? ' · somente acompanhamento' : '';
      sub.textContent = texto + fixo;
    }

    if (acompanha) {
      new MutationObserver(arrumarCartoes).observe(lista, { childList: true });
      arrumarCartoes();
      const estado = id('statusConexao');
      if (estado) new MutationObserver(() => {
        const hora = /às (\d\d:\d\d)/.exec(estado.textContent);
        dizerHora(hora ? 'Atualizado às ' + hora[1] : estado.textContent);
      }).observe(estado, { childList: true });
    } else {
      new MutationObserver(pintarAjustes).observe(lista, { childList: true });
      pintarAjustes();
    }

    // ---- cliente em mais de uma carga: uma linha, com o resto em Apurar ----
    const duas = id('duasCargas');
    if (duas) {
      const arrumar = () => {
        const titulo = duas.querySelector('h2');
        if (!titulo || duas.querySelector('.apurar')) return;
        const quantos = (/\d+ clientes?/.exec(titulo.textContent) || ['Cliente'])[0];
        titulo.innerHTML = icone('alerta');
        titulo.append(el('span', '', el('b', '', quantos + ' em mais de uma carga'), ' nesta data'));
        const b = el('button', 'apurar');
        b.type = 'button';
        const pintar = () => {
          const sim = duas.classList.contains('aberta');
          b.textContent = sim ? 'Fechar' : 'Apurar';
          b.setAttribute('aria-expanded', String(sim));
        };
        b.addEventListener('click', () => { duas.classList.toggle('aberta'); pintar(); });
        pintar();
        titulo.after(b);
      };
      new MutationObserver(arrumar).observe(duas, { childList: true });
      arrumar();
    }

    const filtro = id('seletorMotorista');
    if (filtro) filtro.addEventListener('change', () => setTimeout(pintarResumo));

    // ---- depois de liberada a tela ----
    function liberada() {
      if (ajusta && typeof db !== 'undefined' && db) {
        Object.keys(banco).forEach(colecao => db.collection(colecao).where('data', '==', dia).onSnapshot(achados => {
          const novo = new Map();
          achados.forEach(doc => { const d = doc.data(); novo.set(colecao === 'status_entregas' ? d.codigo : colecao === 'ajustes_rotas' ? d.rota_id : d.rota, d); });
          banco[colecao] = novo;
          pintarAjustes();
          dizerHora('Atualizado às ' + new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' }));
        }, err => console.error(colecao + ':', err)));
      }
      // No computador o mapa do controlador e de vendas fica sempre ao lado.
      const aoLado = () => { if (acompanha && largo.matches) mapa.open = true; };
      aoLado();
      largo.addEventListener('change', aoLado);
      // Veio do botao "Mapa das rotas" da lista.
      if (location.search === '?ver=mapa') {
        history.replaceState(null, '', location.pathname);
        mapa.open = true;
        setTimeout(() => mapa.scrollIntoView({ block: 'center' }), 150);
      }
    }
    if (document.body.classList.contains('bloqueado')) addEventListener('tela-liberada', () => setTimeout(liberada), { once: true });
    else liberada();
  }
})();
