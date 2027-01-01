// So' uma pergunta: alguma tela usa do navegador algo que a moldura nao entrega?
// O que falta em GLOBAIS (montar_paineis.py) iria parar na pagina do SharePoint.
const livres = ['console', 'URL', 'URLSearchParams', 'AbortSignal', 'Response'];
const moldura = ['window', 'document', 'fetch', 'localStorage', 'sessionStorage', 'setTimeout', 'clearTimeout'];
const lista = nomes => Object.fromEntries(nomes.map(n => [n, 'readonly']));
module.exports = [
  { linterOptions: { reportUnusedDisableDirectives: 'off' }, languageOptions: { ecmaVersion: 2023, sourceType: 'module', globals: lista(livres) }, rules: { 'no-undef': 'error' } },
  { files: ['moldura.js'], languageOptions: { globals: lista(moldura) } },
];
