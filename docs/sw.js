// Faz o Rota Certa abrir sem internet. Aqui ficam so' a casca do site, o visual
// e o codigo; as paginas das rotas quem busca e guarda e' o porta.js, depois do
// login. Painel, administracao e analista nao passam por aqui.
const CASCA = 'casca-1';
const ROTAS = 'rotas-guardadas';  // do porta.js: apagada quando a pessoa sai
const FIXOS = 'fixos-1';  // enderecos com versao, que nunca mudam
const ESPERA_MS = 3000;
const RAIZ = new URL('./', self.location).pathname;
const CDN = [
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js',
  'https://www.gstatic.com/firebasejs/10.12.2/firebase-firestore-compat.js',
];
const BASICOS = ['index.html', 'porta.js', 'app.js', 'acesso.js', 'nomes-no-mapa.js', 'app.css', 'visual.css', 'assets/inter.woff2', 'assets/logo-og.png', 'historico/manifest.json', 'foto-chave.json'];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil((async () => {
    const fixos = await caches.open(FIXOS);
    await Promise.allSettled([...CDN.map(u => fixos.add(u)), ...BASICOS.map(b => daRede(RAIZ + b))]);
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const nome of await caches.keys()) if (![CASCA, FIXOS, ROTAS].includes(nome)) await caches.delete(nome);
    await self.clients.claim();
  })());
});

// Endereco usado para guardar, ou null se o arquivo nao for do motorista. Toda
// tela dele e' a mesma casca: uma copia so' atende todas.
function chaveDe(url) {
  if (url.origin !== self.location.origin || !url.pathname.startsWith(RAIZ)) return null;
  let p = url.pathname.slice(RAIZ.length);
  if (p === '' || p.endsWith('/')) p += 'index.html';
  if (/^((guarai|araguatins)\/)?(historico\/\d{4}-\d\d-\d\d\/)?(index\.html|rotas\/[^/]+\.html)$/.test(p)) return RAIZ + 'index.html';
  return /^((app|visual)\.css|(app|porta|acesso|nomes-no-mapa)\.js|assets\/[^/]+|((guarai|araguatins)\/)?historico\/manifest\.json|foto-chave\.json)$/.test(p) ? RAIZ + p : null;
}

// O site passou para outro endereco e o antigo so' redireciona.
const mudouDeEndereco = r => r.redirected && new URL(r.url).origin !== self.location.origin;

async function daRede(chave) {
  const resposta = await fetch(chave, { cache: 'no-cache' });
  if (mudouDeEndereco(resposta)) return resposta;  // nao guarda: e' do site novo
  const guardadas = await caches.open(CASCA);
  if (resposta.ok) await guardadas.put(chave, resposta.clone());
  else if (resposta.status === 404) await guardadas.delete(chave);
  return resposta;
}

const guardada = async chave => (await caches.open(CASCA)).match(chave);

async function responder(chave, ehPagina, rede, aberta) {
  // A casca e' uma so': no site novo, volta para a pagina que foi aberta.
  const noNovo = r => Response.redirect(r.url.replace(/index\.html$/, '') + aberta, 302);
  // Visual e figuras nao podem segurar a tela: esperam menos pela rede.
  const espera = /\.(js|css|png|woff2)$/.test(chave) ? 1500 : ESPERA_MS;
  const demora = new Promise(ok => setTimeout(ok, espera));
  try {
    const r = await Promise.race([rede, demora]);
    // O navegador recusa abrir uma pagina ja' redirecionada: manda ir ate' la'.
    if (r && ehPagina && mudouDeEndereco(r)) return noNovo(r);
    if (r && r.status < 500) return r;
  } catch (err) { /* sem internet */ }
  const copia = await guardada(chave);
  if (copia) return copia;
  try {
    const r = await rede;
    return ehPagina && mudouDeEndereco(r) ? noNovo(r) : r;
  } catch (err) {
    if (!ehPagina) return Response.error();
    return new Response('<!doctype html><html lang="pt-br"><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1"><title>Sem internet</title>' +
      '<body style="font-family:system-ui,sans-serif;text-align:center;padding:20vh 24px">' +
      '<h1 style="font-size:1.3rem">Sem internet</h1><p>O aplicativo ainda não estava guardado no celular.</p>',
      { headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }
}

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  if (CDN.includes(url.href)) {
    e.respondWith(caches.match(url.href, { cacheName: FIXOS }).then(r => r || fetch(e.request)));
    return;
  }
  const chave = chaveDe(url);
  if (!chave) return;
  const rede = daRede(chave);
  e.waitUntil(rede.catch(() => {}));
  e.respondWith(responder(chave, e.request.mode === 'navigate', rede, url.pathname.slice(RAIZ.length)));
});
