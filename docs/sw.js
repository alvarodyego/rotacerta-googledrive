// Faz o Rota Certa abrir sem internet. Com internet vale sempre a rota do
// site; a copia guardada so' entra se a rede falhar ou demorar demais.
// Painel, administracao e analista nao passam por aqui.
const PAGINAS = 'paginas';
const FIXOS = 'fixos-1';  // enderecos com versao, que nunca mudam
const ESPERA_MS = 6000;
const DIAS_GUARDADOS = 3;
const RAIZ = new URL('./', self.location).pathname;
const CDN = [
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js',
  'https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js',
];
const BASICOS = ['index.html', 'app.js', 'acesso.js', 'nomes-no-mapa.js', 'app.css', 'visual.css', 'assets/inter.woff2', 'assets/logo-og.png', 'historico/manifest.json', 'foto-chave.json'];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil((async () => {
    const fixos = await caches.open(FIXOS);
    await Promise.allSettled([...CDN.map(u => fixos.add(u)), ...BASICOS.map(b => daRede(RAIZ + b))]);
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const nome of await caches.keys()) if (nome !== PAGINAS && nome !== FIXOS) await caches.delete(nome);
    await self.clients.claim();
  })());
});

// Endereco usado para guardar, ou null se o arquivo nao for do motorista.
function chaveDe(url) {
  if (url.origin !== self.location.origin || !url.pathname.startsWith(RAIZ)) return null;
  let p = url.pathname.slice(RAIZ.length);
  if (p === '' || p.endsWith('/')) p += 'index.html';
  const doMotorista = /^((guarai|araguatins)\/)?(historico\/\d{4}-\d\d-\d\d\/)?(index\.html|rotas\/[^/]+\.html)$/.test(p) ||
    /^(app\.(js|css)|visual\.css|acesso\.js|nomes-no-mapa\.js|assets\/[^/]+|((guarai|araguatins)\/)?historico\/manifest\.json|foto-chave\.json)$/.test(p);
  return doMotorista ? RAIZ + p : null;
}

// O site passou para outro endereco e o antigo so' redireciona.
const mudouDeEndereco = r => r.redirected && new URL(r.url).origin !== self.location.origin;

async function daRede(chave) {
  const resposta = await fetch(chave, { cache: 'no-cache' });
  if (mudouDeEndereco(resposta)) return resposta;  // nao guarda: e' do site novo
  const guardadas = await caches.open(PAGINAS);
  if (resposta.ok) await guardadas.put(chave, resposta.clone());
  else if (resposta.status === 404) await guardadas.delete(chave);
  return resposta;
}

async function guardada(chave, ehPagina) {
  const r = await (await caches.open(PAGINAS)).match(chave);
  if (!r || !ehPagina) return r;
  // Marca a pagina para o app.js avisar que ela e' a copia do celular.
  const texto = (await r.text()).replace('<html ', '<html data-guardada ');
  return new Response(texto, { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
}

async function responder(chave, ehPagina, rede) {
  // Visual e figuras nao podem segurar a tela: esperam menos pela rede.
  const espera = /\.(js|css|png|woff2)$/.test(chave) ? 1500 : ESPERA_MS;
  const demora = new Promise(ok => setTimeout(ok, espera));
  try {
    const r = await Promise.race([rede, demora]);
    // O navegador recusa abrir uma pagina ja' redirecionada: manda ir ate' la'.
    if (r && ehPagina && mudouDeEndereco(r)) return Response.redirect(r.url, 302);
    if (r && r.status < 500) return r;
  } catch (err) { /* sem internet */ }
  const copia = await guardada(chave, ehPagina);
  if (copia) return copia;
  try {
    const r = await rede;
    return ehPagina && mudouDeEndereco(r) ? Response.redirect(r.url, 302) : r;
  } catch (err) {
    if (!ehPagina) return Response.error();
    return new Response('<!doctype html><html lang="pt-br"><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Sem internet</title>' +
      '<body style="font-family:system-ui,sans-serif;text-align:center;padding:20vh 24px">' +
      '<h1 style="font-size:1.3rem">Sem internet</h1><p>Esta tela ainda não estava guardada no celular.</p>' +
      '<p><a href="' + RAIZ + 'index.html">Voltar para as rotas do dia</a></p>',
      { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }
}

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || e.request.headers.has('x-conferir')) return;
  const url = new URL(e.request.url);
  if (CDN.includes(url.href)) {
    e.respondWith(caches.match(url.href, { cacheName: FIXOS }).then(r => r || fetch(e.request)));
    return;
  }
  const chave = chaveDe(url);
  if (!chave) return;
  const rede = daRede(chave);
  e.waitUntil(rede.catch(() => {}));
  e.respondWith(responder(chave, e.request.mode === 'navigate', rede));
});

// A lista do dia manda os enderecos das rotas, para todas abrirem na rua
// mesmo sem sinal. Aproveita para apagar as que sairam da lista.
self.addEventListener('message', e => {
  if (!e.data || !Array.isArray(e.data.rotas)) return;
  e.waitUntil((async () => {
    const chaves = new Set(e.data.rotas.map(u => chaveDe(new URL(u))).filter(Boolean));
    await Promise.allSettled([...chaves].map(daRede));
    const guardadas = await caches.open(PAGINAS);
    // So' a pasta de rotas da revenda que mandou a lista.
    const pastas = new Set([...chaves].map(c => c.slice(0, c.lastIndexOf('/') + 1)));
    const limite = new Date(Date.now() - DIAS_GUARDADOS * 864e5).toISOString().slice(0, 10);
    for (const pedido of await guardadas.keys()) {
      const p = new URL(pedido.url).pathname;
      const dia = (p.match(/historico\/(\d{4}-\d\d-\d\d)\//) || [])[1];
      if (dia ? dia < limite : pastas.has(p.slice(0, p.lastIndexOf('/') + 1)) && !chaves.has(p)) await guardadas.delete(pedido);
    }
  })());
});
