// Caminhoes ao vivo (rastreador Infleet) para a gestao, no painel do controlador,
// no Painel ADM Geral e na rota aberta. O supervisor de vendas nao ve (decisao da empresa, 30/12/2026).
// So' funciona no aparelho liberado: a chave chega pelo botao da aba Caminhoes do
// SharePoint, que so' a gestao abre, e fica guardada aqui.
// Este site e' aberto: a chave e as posicoes NUNCA podem ir para o repositorio
// nem para o Firestore. Sem a chave, a ponte (Supabase) nao responde.
(async function () {
  if (/\/vendas(\.html)?$/.test(location.pathname)) return;
  // Em aparelho ja' liberado, quem entrou como motorista ou supervisor tambem nao ve.
  try {
    const eu = JSON.parse(localStorage.getItem('acesso_login'));
    if (eu && ['motorista', 'supervisor'].includes(eu.usuario.perfil)) return;
  } catch (e) { /* sem login guardado */ }
  const PONTE = 'https://nehrokxgytzigccwmtru.supabase.co/functions/v1/posicoes';
  const LIBERAR = 'https://distribuidoraog907.sharepoint.com/sites/BASEDEDADOSBI/SitePages/Pedidos-e-Altera%C3%A7%C3%B5es.aspx?ver=mapa';
  const GUARDA = 'acesso_caminhoes';
  const INTERVALO_MS = 20000;
  // Coordenada do cadastro e rastreador erram alguns metros, e o caminhao para
  // na rua: ate' NO_CLIENTE_M vale como "no cliente".
  const NO_CLIENTE_M = 150, PERTO_M = 400, NA_BASE_M = 300;
  const SEM_SINAL_MIN = 30;  // desligado, o caminhao manda posicao a cada 10

  let chave = '';
  const recebida = /^#caminhoes=([\w-]{20,200})$/.exec(location.hash);
  try {
    if (recebida) localStorage.setItem(GUARDA, recebida[1]);
    chave = localStorage.getItem(GUARDA) || '';
  } catch (e) { chave = recebida ? recebida[1] : ''; }
  // Tira a chave do endereco, para nao ir junto se o link for copiado.
  if (recebida) history.replaceState(null, '', location.pathname + location.search);

  const noPainel = !!document.getElementById('detalhesMapaGeral');
  if (!chave && !noPainel) return;
  // O controlador e o adm veem a frota inteira, mesmo o veiculo que nao esta' em rota.
  const noAdm = noPainel && /\/admin(\.html)?$/.test(location.pathname);
  const frota = noPainel && (noAdm || /\/painel(\.html)?$/.test(location.pathname));

  // Botao "Ver todos os caminhoes" (pedido da empresa, 01/01/2027). A lista so'
  // aparece depois do toque; antes dele, cada rota do painel diz so' onde o
  // caminhao dela esta' (evento caminhoes-ao-vivo, lido por painel.js).
  const barra = document.createElement('div'), verTodos = document.createElement('button');
  const ROTULO = 'Ver todos os caminhões';
  const VER = '?ver=caminhoes';
  if (frota) {
    // painel.js troca estes dois pelos botoes Caminhoes e Relatorio.
    verTodos.type = 'button';
    verTodos.id = 'verCaminhoes';
    verTodos.textContent = ROTULO;
    barra.append(verTodos);
    document.getElementById('detalhesMapaGeral').after(barra);
    porRelatorio();
  }

  // Exportar o relatorio dos motoristas (pedido da empresa, 01/01/2027). No site,
  // vem do servico "relatorio" com a entrada do painel (adm e controlador), sem
  // conta Microsoft; nos paineis de dentro do SharePoint, e' o arquivo de la'.
  // NUNCA traga os dados dela para este site, que e' aberto.
  // O relatorio e' so' de Araguaina (registrar_paradas.py), a partir de 12/2026.
  function porRelatorio() {
    if (/\/(guarai|araguatins)\//.test(location.pathname)) return;
    const SITE = 'https://distribuidoraog907.sharepoint.com/sites/BASEDEDADOSBI';
    const ARQUIVO = '/sites/BASEDEDADOSBI/ConfirmacoesEntrega/3674/GERAL/LOCALIZACAO/PARADAS/RELATORIO MOTORISTAS ';
    const gaveta = document.createElement('details');
    gaveta.id = 'exportarRelatorio';
    gaveta.style.cssText = 'max-width:420px;margin:10px auto 0;font-size:.95rem';
    gaveta.innerHTML = '<summary style="display:flex;align-items:center;justify-content:center;box-sizing:border-box;min-height:48px;padding:10px 16px;border:1px solid #0a6b41;border-radius:10px;background:#fff;color:#0a6b41;font-weight:600;cursor:pointer">\u{1F4CA} Exportar relatório dos motoristas</summary>' +
      '<div style="padding:12px 2px 2px"><label for="mesRelatorio" style="display:block;margin-bottom:4px;font-weight:600">Mês do relatório</label>' +
      '<select id="mesRelatorio" autocomplete="off" style="box-sizing:border-box;width:100%;min-height:46px;padding:8px 10px;border:1px solid #c3ccc7;border-radius:8px;background:#fff;color:#1d2722;font:inherit;font-size:1rem"></select>' +
      '<a id="baixarRelatorio" target="_blank" rel="noopener" style="display:flex;align-items:center;justify-content:center;min-height:48px;margin:10px 0;border-radius:10px;background:#0a6b41;color:#fff;font-weight:600;text-decoration:none">Baixar planilha (Excel)</a>' +
      '<p id="erroRelatorio" role="alert" hidden style="margin:0;color:#b91c1c"></p></div>';
    const mes = gaveta.querySelector('select'), baixar = gaveta.querySelector('a');
    const apontar = () => { baixar.href = SITE + '/_layouts/15/download.aspx?SourceUrl=' + encodeURIComponent(ARQUIVO + mes.value + '.xlsx'); };
    const hoje = new Date();
    // No dia 1o o mes novo ainda esta' vazio: abre no mes de ontem.
    const ontem = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() - 1);
    for (let m = new Date(hoje.getFullYear(), hoje.getMonth(), 1); m >= new Date(2026, 11, 1); m.setMonth(m.getMonth() - 1)) {
      const numero = String(m.getMonth() + 1).padStart(2, '0') + m.getFullYear();
      const atual = m.getMonth() === ontem.getMonth() && m.getFullYear() === ontem.getFullYear();
      mes.append(new Option(m.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' }), numero, atual, atual));
    }
    mes.addEventListener('change', apontar);
    apontar();
    if (window.Porta) pelaEntrada(mes, baixar, gaveta.querySelector('p'));
    barra.append(gaveta);
  }

  function pelaEntrada(mes, baixar, erro) {
    const SERVICO = 'https://nehrokxgytzigccwmtru.supabase.co/functions/v1/relatorio?forceFunctionRegion=sa-east-1';
    const rotulo = baixar.textContent;
    let baixando = false;
    baixar.removeAttribute('target');
    baixar.setAttribute('role', 'button');
    mes.addEventListener('change', () => { erro.hidden = true; });
    baixar.addEventListener('click', async ev => {
      ev.preventDefault();
      if (baixando) return;
      baixando = true;
      erro.hidden = true;
      baixar.textContent = 'Baixando...';
      const qual = mes.value;
      try {
        let eu = null;
        try { eu = JSON.parse(localStorage.getItem('acesso_login')); } catch (e) { /* sem entrada individual */ }
        const r = await fetch(SERVICO, { method: 'POST', headers: { 'content-type': 'application/json' },
          signal: AbortSignal.timeout ? AbortSignal.timeout(30000) : undefined,
          body: JSON.stringify({ mes: qual, sessao: eu && eu.sessao, antiga: sessionStorage.getItem('painel_desbloqueado') }) });
        const dados = await r.json().catch(() => ({}));
        if (!r.ok) throw Object.assign(new Error(dados.erro || 'O serviço não respondeu. Tente de novo.'), { doServico: true });
        const bytes = Uint8Array.from(atob(dados.arquivo), c => c.charCodeAt(0));
        const a = document.createElement('a');
        a.href = URL.createObjectURL(new Blob([bytes], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }));
        a.download = 'RELATORIO MOTORISTAS ' + qual + '.xlsx';
        document.body.append(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      } catch (err) {
        erro.textContent = err.doServico ? err.message : 'Não foi possível baixar. Confira a internet e tente de novo.';
        erro.hidden = false;
      }
      baixar.textContent = rotulo;
      baixando = false;
    });
  }

  // A posicao e' a de agora: nao faz sentido em cima de uma rota antiga.
  // Vale a do ultimo dia que teve rota, porque a carga de um dia e' entregue no
  // proximo dia de trabalho. Com feriado, a lista de datas do site e' que sabe.
  const iso = d => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(n => String(n).padStart(2, '0')).join('-');
  const anterior = new Date();
  do anterior.setDate(anterior.getDate() - 1); while (anterior.getDay() === 0);
  if (location.pathname.includes('/historico/') && DATA_ISO < iso(anterior)) {
    const raiz = location.pathname.split('/historico/')[0];
    const ultima = await fetch(raiz + '/historico/manifest.json', { cache: 'no-cache' }).then(r => r.json())
      .then(dias => dias.map(d => d.data).filter(d => d < iso(new Date())).sort().pop())
      .catch(() => '');
    if (DATA_ISO !== ultima) {
      // Dia antigo: a posicao de agora abre na tela de hoje.
      verTodos.addEventListener('click', () => { location.href = raiz + (noAdm ? '/admin.html' : '/painel.html') + VER; });
      return;
    }
  }

  const estilo = document.createElement('style');
  estilo.textContent = '.ao-vivo{max-width:720px;margin:0 auto;padding:10px 12px 0;font-size:.9rem}.ao-vivo p{margin:0 0 6px;color:#55625b;font-size:.85rem}' +
    '.ao-vivo .caminhao{display:block;width:100%;min-height:46px;margin:0 0 6px;padding:8px 12px;border:1px solid #d9e0dc;border-left:5px solid #64748b;border-radius:10px;background:#fff;color:#1d2722;font:inherit;text-align:left;overflow-wrap:anywhere;cursor:pointer}' +
    '.ao-vivo .caminhao:disabled{cursor:default;opacity:.75}.ao-vivo .caminhao small{display:block;color:#55625b}.ao-vivo .andando{border-left-color:#15803d}.ao-vivo .parado{border-left-color:#1d4ed8}.ao-vivo .no-cliente{border-left-color:#7e22ce}.ao-vivo .sem-sinal{border-left-color:#a16207}' +
    '.pino-caminhao{display:flex;flex-direction:column;align-items:center;white-space:nowrap}.pino-caminhao i{width:30px;height:30px;border-radius:50%;border:3px solid #fff;background:#64748b;box-shadow:0 1px 6px rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;font-style:normal;font-size:15px}' +
    '.pino-caminhao span{margin-top:2px;padding:1px 6px;border-radius:6px;background:#212529;color:#fff;font:700 11px/1.4 system-ui,sans-serif}.pino-caminhao.andando i{background:#15803d}.pino-caminhao.parado i{background:#1d4ed8}.pino-caminhao.no-cliente i{background:#7e22ce}.pino-caminhao.sem-sinal i{background:#a16207}.pino-caminhao.fora{opacity:.9}.pino-caminhao.fora span{background:#fff;color:#1d2722;border:1px solid #64748b}' +
    '.ao-vivo .tipo-veiculo{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;margin:0 0 8px;color:#55625b;font-size:.85rem}.ao-vivo .tipo-veiculo[hidden]{display:none}.ao-vivo .tipo-veiculo select{flex:1 1 200px;min-height:44px;padding:8px 10px;border:1px solid #c3ccc7;border-radius:8px;background:#fff;font-size:1rem}' +
    '.ao-vivo summary{min-height:46px;margin:0 0 6px;padding:11px 12px;border:1px solid #d9e0dc;border-radius:10px;background:#fff;font-weight:700;cursor:pointer}.ao-vivo .frota-mapa{min-height:44px;margin:0 0 6px;padding:8px 14px;border:1px solid #64748b;border-radius:10px;background:#fff;color:#1d2722;font:inherit;cursor:pointer}';
  document.head.append(estilo);

  const caixa = document.createElement('section');
  caixa.className = 'ao-vivo';
  caixa.setAttribute('aria-label', 'Caminhões ao vivo');
  const ancora = noPainel ? document.getElementById('detalhesMapaGeral') : document.querySelector('.mapa-caixa') || document.getElementById('mapa');
  (frota ? barra : ancora).after(caixa);
  caixa.hidden = frota;
  // Tipo do veiculo: vem da ponte. Abre sempre em pesados (pedido da empresa,
  // 31/12/2026). Fica fora do que e' refeito a cada 20 segundos.
  const corpo = document.createElement('div'), barraTipo = document.createElement('label'), tipoSel = document.createElement('select');
  tipoSel.innerHTML = '<option value="pesado" selected>Pesados (caminhões)</option><option value="leve">Leves (carros pequenos)</option><option value="">Todos</option>';
  tipoSel.autocomplete = 'off';
  barraTipo.className = 'tipo-veiculo';
  barraTipo.hidden = true;
  barraTipo.append('Tipo de veículo ', tipoSel);
  caixa.append(barraTipo, corpo);

  function criar(tag, texto, classe) {
    const el = document.createElement(tag);
    if (texto) el.textContent = texto;
    if (classe) el.className = classe;
    return el;
  }

  function pedirLiberacao(texto) {
    const p = criar('p', texto + ' ');
    const a = criar('a', 'Liberar este aparelho pelo SharePoint');
    a.href = LIBERAR;
    p.append(a, ' (só a gestão).');
    barraTipo.hidden = true;
    corpo.replaceChildren(p);
  }

  const comTraco = k => k.length === 7 ? k.slice(0, 3) + '-' + k.slice(3) : k;
  const soPlaca = s => String(s || '').replace(/\W/g, '').toUpperCase();

  const origem = noPainel ? ORIGEM_GERAL : ORIGEM;

  // O rotulo ja' traz a troca de placa ou de motorista feita no painel.
  function rotas() {
    return noPainel ? gruposParaMapa(motoristaFiltroAtual())
      : [{ rotulo: document.querySelector('header h1').textContent, paradas: paradasEfetivas }];
  }

  function caminhoes() {
    const porPlaca = new Map();
    rotas().forEach(r => {
      const corte = r.rotulo.indexOf(' - ');
      const placa = r.rotulo.slice(0, corte), motorista = r.rotulo.slice(corte + 3);
      const c = porPlaca.get(soPlaca(placa)) || { placa, motoristas: [], paradas: [] };
      if (!c.motoristas.includes(motorista)) c.motoristas.push(motorista);
      c.paradas.push(...r.paradas);
      porPlaca.set(soPlaca(placa), c);
    });
    return porPlaca;
  }

  const tempo = min => min < 1 ? 'menos de 1 min' : min < 60 ? min + ' min'
    : min < 1440 ? Math.floor(min / 60) + 'h' + String(min % 60).padStart(2, '0') : Math.floor(min / 1440) + ' dia(s)';
  const metros = m => m < 1000 ? Math.max(10, Math.round(m / 10) * 10) + ' m' : (m / 1000).toFixed(1).replace('.', ',') + ' km';
  const nome = x => x.p.cliente + ' (parada ' + x.p.seq + ')';

  // Diz por escrito onde o caminhao esta', comparado com as paradas da rota.
  function situacao(v, paradas) {
    const aqui = L.latLng(v.lat, v.lon);
    const perto = paradas.filter(p => p.lat !== null).map(p => ({ p, m: aqui.distanceTo([p.lat, p.lon]) })).sort((a, b) => a.m - b.m);
    const mais = perto[0];
    const semSinal = Math.round((Date.now() - Date.parse(v.em)) / 60000);
    const vale = semSinal <= SEM_SINAL_MIN;
    const noCliente = perto.filter(x => x.m <= NO_CLIENTE_M);
    if (vale && v.vel > 3) {
      return ['andando', 'Em movimento, ' + v.vel + ' km/h' + (mais ? '. Mais perto: ' + nome(mais) + ', a ' + metros(mais.m) : ''), 'Andando, ' + v.vel + ' km/h'];
    }
    const lugar = noCliente.length ? 'No cliente ' + noCliente.slice(0, 3).map(nome).join(' ou ')
      : mais && mais.m <= PERTO_M ? 'Perto do cliente ' + nome(mais) + ', a ' + metros(mais.m)
      : aqui.distanceTo([origem.lat, origem.lon]) <= NA_BASE_M ? 'Na saída da distribuidora'
      : !paradas.length ? ''
      : 'Fora dos clientes da rota' + (mais ? '. Mais perto: ' + nome(mais) + ', a ' + metros(mais.m) : '');
    if (!vale) return ['sem-sinal', 'Sem posição nova há ' + tempo(semSinal) + (lugar && '. Última: ' + lugar), 'Sem sinal há ' + tempo(semSinal)];
    const desde = Date.parse(v.desde || '');
    const ha = desde ? ' há ' + (v.desdeMais ? 'mais de ' : '') + tempo(Math.max(0, Math.round((Date.now() - desde) / 60000))) : '';
    return [noCliente.length ? 'no-cliente' : 'parado', (!lugar ? 'Parado' : lugar + (/Mais perto/.test(lugar) ? '. Parado' : ', parado')) + ha + (v.lig ? ', motor ligado' : ''),
      noCliente.length ? 'No cliente' : 'Parado' + ha];
  }

  const motoristaEscolhido = () => noPainel && motoristaFiltroAtual();
  let pedidas = new Set();  // placas da ultima consulta
  let semPosicao = [];      // da frota, mas o rastreador nao responde
  let tipos = new Map();    // placa -> 'pesado', 'leve' ou '' (sem cadastro)
  let posicoes = null, falhou = false, camada = null, mapaDaCamada = null;
  let listaAberta = false;
  let enquadrarTodos = false;  // pediram a frota e a posicao ainda nao chegou
  const mapaAtual = () => noPainel ? mapaGeralInstancia : (window.mapaDaRota || {}).mapa;

  // Placa sem cadastro conta como pesada: nada some sem alguem ter dito que e' leve.
  const doTipo = k => barraTipo.hidden || !tipoSel.value || (tipos.get(k) === 'leve') === (tipoSel.value === 'leve');

  // Leva o mapa ate' todos os veiculos do tipo escolhido.
  function enquadrar() {
    ancora.open = true;
    setTimeout(() => {
      const m = mapaAtual(), pontos = [...posicoes].filter(([k]) => doTipo(k)).map(([, v]) => [v.lat, v.lon]);
      if (!m || !pontos.length) return;
      m.invalidateSize();
      m.fitBounds(pontos, { padding: [30, 30] });
      m.getContainer().scrollIntoView({ block: 'center' });
    }, 150);
  }

  // Uma frase curta por placa em rota. A carga de hoje so' sai no proximo dia:
  // ate' la', o caminhao ainda esta' na rua com a anterior.
  function contarAoPainel() {
    if (!noPainel || !posicoes) return;
    const situacoes = new Map();
    if (DATA_ISO < iso(new Date())) caminhoes().forEach((c, k) => {
      const v = posicoes.get(k);
      if (!v) return;
      const [classe, , curto] = situacao(v, c.paradas);
      situacoes.set(k, [classe, curto]);
    });
    window.situacaoDosCaminhoes = situacoes;
    dispatchEvent(new Event('caminhoes-ao-vivo'));
  }

  function desenhar() {
    contarAoPainel();
    if (!posicoes) {
      corpo.replaceChildren(criar('p', falhou ? 'A posição ao vivo não respondeu. Tentando de novo...' : 'Buscando a posição dos caminhões...'));
      return;
    }
    const mapa = mapaAtual();
    // O painel refaz o mapa a cada mudanca: a camada acompanha o mapa novo.
    if (mapa !== mapaDaCamada) { camada = mapa ? L.layerGroup().addTo(mapa) : null; mapaDaCamada = mapa; }
    if (camada) camada.clearLayers();
    const hora = new Date().toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
    const itens = [criar('p', falhou ? 'A posição ao vivo parou de responder. Mostrando a última recebida.'
      : 'Posição das ' + hora)];
    const emRota = caminhoes();
    const criarLinha = (c, k, fora) => {
      const v = posicoes.get(k);
      const linha = criar('button', '', 'caminhao');
      linha.type = 'button';
      const titulo = c.motoristas.length ? ' · ' + c.motoristas.join(' / ') : '';
      linha.append(criar('b', c.placa), titulo);
      if (!barraTipo.hidden && tipos.get(k) === '') linha.append(criar('small', 'Tipo de veículo não cadastrado'));
      if (!v) {
        linha.disabled = true;
        linha.append(criar('small', fora || pedidas.has(k) ? 'Esta placa não tem posição no rastreador.' : 'Buscando a posição...'));
      } else {
        const [classe, texto] = situacao(v, c.paradas);
        linha.classList.add(classe);
        const quando = new Date(v.em).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
        linha.append(criar('small', texto + ' · ' + quando), criar('small', v.end || 'Endereço não informado'));
        if (camada) {
          const pino = criar('div', '', 'pino-caminhao ' + classe + (fora ? ' fora' : ''));
          pino.append(criar('i', '\u{1F69A}'), criar('span', c.placa));
          const balao = criar('div');
          balao.append(criar('b', c.placa + (titulo || ' · Fora das rotas deste painel')), criar('br'), texto + ' · ' + quando, criar('br'), v.end || '');
          L.marker([v.lat, v.lon], { zIndexOffset: fora ? 1000 : 2000, icon: L.divIcon({ className: '', html: pino, iconSize: [90, 50], iconAnchor: [45, 18] }) })
            .bindPopup(balao).addTo(camada);
        }
        linha.addEventListener('click', () => {
          if (noPainel) ancora.open = true;  // abre o mapa, se estiver fechado
          setTimeout(() => {
            const m = mapaAtual();
            if (!m) return;
            m.invalidateSize();
            m.setView([v.lat, v.lon], Math.max(m.getZoom(), 15));
            m.getContainer().scrollIntoView({ block: 'center' });
          }, 150);
        });
      }
      return linha;
    };
    emRota.forEach((c, k) => { if (doTipo(k)) itens.push(criarLinha(c, k)); });
    // Com um motorista escolhido no filtro, fica so' o caminhao dele.
    const fora = frota && !motoristaEscolhido() ? [...new Set([...posicoes.keys(), ...semPosicao])].filter(k => !emRota.has(k) && doTipo(k)).sort() : [];
    if (fora.length) {
      const grupo = criar('details'), todos = criar('button', barraTipo.hidden || !tipoSel.value ? 'Ver toda a frota no mapa' : 'Ver estes veículos no mapa', 'frota-mapa');
      const antes = corpo.querySelector('details');
      if (antes) listaAberta = antes.open;  // a lista e' refeita a cada consulta
      grupo.open = listaAberta;
      todos.type = 'button';
      todos.addEventListener('click', enquadrar);
      grupo.append(criar('summary', 'Fora das rotas deste painel: ' + fora.length + (fora.length === 1 ? ' veículo' : ' veículos')),
        todos, ...fora.map(k => criarLinha({ placa: comTraco(k), motoristas: [], paradas: [] }, k, true)));
      itens.push(grupo);
    }
    corpo.replaceChildren(...itens);
    if (enquadrarTodos) { enquadrarTodos = false; enquadrar(); }
    if ([...caminhoes().keys()].some(k => !pedidas.has(k))) buscar();  // placa trocada no painel
  }

  let ocupado = false, relogio = null;
  async function buscar() {
    if (ocupado || !chave || document.hidden) return;
    ocupado = true;
    try {
      pedidas = new Set(caminhoes().keys());
      const r = await fetch(PONTE, {
        method: 'POST', credentials: 'omit', signal: AbortSignal.timeout(18000),
        headers: { 'Content-Type': 'application/json', 'x-chave': chave },
        body: JSON.stringify(frota ? { todos: true } : { placas: [...pedidas] })
      });
      if (r.status === 401) {
        chave = '';
        clearInterval(relogio);
        try { localStorage.removeItem(GUARDA); } catch (e) { /* sem armazenamento */ }
        if (camada) camada.clearLayers();
        if (noPainel) pedirLiberacao('A liberação deste aparelho não vale mais.');
        else caixa.remove();
        return;
      }
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const lista = await r.json(), temPosicao = v => Number.isFinite(v.lat) && Number.isFinite(v.lon) && !!Date.parse(v.em);
      posicoes = new Map(lista.filter(temPosicao).map(v => [soPlaca(v.placa), v]));
      semPosicao = lista.filter(v => !temPosicao(v)).map(v => soPlaca(v.placa));
      tipos = new Map(lista.filter(v => typeof v.tipo === 'string').map(v => [soPlaca(v.placa), v.tipo]));
      // Na rota aberta so' ha' o caminhao dela: la' nao ha' o que filtrar.
      barraTipo.hidden = !frota || !tipos.size;
      falhou = false;
    } catch (err) {
      falhou = true;
      console.error('Posicao ao vivo indisponivel:', err);
    } finally { ocupado = false; }
    if (chave) desenhar();
  }

  if (frota) {
    verTodos.addEventListener('click', () => {
      const mostrar = sim => { caixa.hidden = !sim; dispatchEvent(new CustomEvent('caminhoes-lista', { detail: sim })); };
      if (!caixa.hidden) {  // segundo toque: fecha de novo
        enquadrarTodos = false;
        mostrar(false);
        return;
      }
      mostrar(true);
      if (!chave) { caixa.scrollIntoView({ block: 'center' }); return; }
      // Todos mesmo: sem o filtro de motorista e com a lista dos que estao sem rota.
      const filtro = document.getElementById('seletorMotorista');
      if (filtro && filtro.value) { filtro.value = ''; filtro.dispatchEvent(new Event('change')); }
      tipoSel.value = 'pesado';
      listaAberta = enquadrarTodos = true;
      const grupo = corpo.querySelector('details');
      if (grupo) grupo.open = true;
      ancora.open = true;
      desenhar();
      buscar();
    });
    // Veio do botao de um dia antigo.
    if (location.search === VER) {
      history.replaceState(null, '', location.pathname);
      setTimeout(() => verTodos.click());
    }
  }

  if (!chave) { pedirLiberacao('A posição dos caminhões ao vivo ainda não está liberada aqui.'); return; }
  // O painel chama isto quando refaz o mapa ou muda o filtro de motorista.
  window.desenharCaminhoes = () => { if (chave) desenhar(); };
  if (noPainel) {
    const filtro = document.getElementById('seletorMotorista');
    if (filtro) filtro.addEventListener('change', () => setTimeout(desenhar));
  } else addEventListener('mapa-pronto', () => { if (posicoes) desenhar(); });
  tipoSel.addEventListener('change', desenhar);
  desenhar();
  buscar();
  relogio = setInterval(buscar, INTERVALO_MS);
  document.addEventListener('visibilitychange', buscar);
})();
