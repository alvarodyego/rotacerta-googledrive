// Nome do cliente ao lado de cada pino, sem precisar tocar. Usado na rota do
// motorista e no mapa dos paineis.
// Onde os nomes ficariam um em cima do outro, aparece so' o que cabe; os demais
// surgem ao aproximar o mapa.
(function () {
  const estilo = document.createElement('style');
  estilo.textContent = '.nome-no-mapa{width:auto!important;height:auto!important;padding:1px 5px;border-radius:5px;background:rgba(255,255,255,.93);' +
    'box-shadow:0 1px 3px rgba(0,0,0,.35);color:#1d2722;font:600 11px/16px system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;white-space:nowrap;cursor:pointer}';
  document.head.appendChild(estilo);
  const ALTURA = 18, FOLGA = 3, MAXIMO = 24;
  const regua = document.createElement('canvas').getContext('2d');
  regua.font = '600 11px system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif';

  const curto = nome => {
    const n = String(nome || '').replace(/\s+/g, ' ').trim();
    return n.length > MAXIMO ? n.slice(0, MAXIMO - 1).trimEnd() + '…' : n;
  };

  // itens: [{ marcador, nome, raio }], do mais importante para o menos.
  window.mostrarNomesNoMapa = function (mapa, itens) {
    if (!mapa.getPane('nomes')) mapa.createPane('nomes').style.zIndex = 590;  // embaixo dos pinos
    const camada = L.layerGroup().addTo(mapa);
    const dados = itens.map(i => {
      const texto = curto(i.nome);
      return { ...i, texto, largura: Math.ceil(regua.measureText(texto).width) + 12 };
    }).filter(d => d.texto);

    function desenhar() {
      camada.clearLayers();
      const pontos = dados.map(d => mapa.latLngToLayerPoint(d.marcador.getLatLng()));
      const caixa = (x, y, l, a) => ({ x, y, x2: x + l, y2: y + a });
      const pinos = dados.map((d, i) => caixa(pontos[i].x - d.raio, pontos[i].y - d.raio, 2 * d.raio, 2 * d.raio));
      const postos = [], canto = mapa.containerPointToLayerPoint([0, 0]), tela = mapa.getSize();
      const bate = (a, b) => a.x < b.x2 && a.x2 > b.x && a.y < b.y2 && a.y2 > b.y;
      dados.forEach((d, i) => {
        const p = pontos[i], r = d.raio + FOLGA, l = d.largura;
        const lugares = [
          [p.x + r, p.y - ALTURA / 2], [p.x - r - l, p.y - ALTURA / 2],
          [p.x - l / 2, p.y + r], [p.x - l / 2, p.y - r - ALTURA]
        ];
        // Primeiro os lados em que o nome cabe inteiro na tela.
        const naTela = ([x]) => x >= canto.x && x + l <= canto.x + tela.x;
        for (const [x, y] of [...lugares.filter(naTela), ...lugares.filter(q => !naTela(q))]) {
          const c = caixa(x, y, l, ALTURA);
          if (pinos.some((o, j) => j !== i && bate(c, o)) || postos.some(o => bate(c, o))) continue;
          postos.push(c);
          const el = document.createElement('div');
          el.textContent = d.texto;
          L.marker(d.marcador.getLatLng(), {
            pane: 'nomes', keyboard: false,
            icon: L.divIcon({ className: 'nome-no-mapa', html: el, iconSize: null, iconAnchor: [p.x - x, p.y - y] })
          }).on('click', () => d.marcador.openPopup()).addTo(camada);
          break;
        }
      });
    }
    mapa.on('zoomend', desenhar);
    mapa.whenReady(desenhar);
  };
})();
