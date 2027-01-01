// Entrega as paginas das rotas so' para quem entrou. O robo grava (identidade
// do GitHub, como na funcao "banco"); o site (docs/porta.js) le com a sessao.
// O motorista recebe apenas a propria rota, e a lista ja' vem so' com ela.
// Com a exigencia de senha dos motoristas desligada no painel de senhas, as
// telas do motorista sao entregues sem entrada: e' a saida de emergencia.
// Este arquivo e' a copia do que esta' no ar (Supabase, funcao "rotas").
// Nada de sessao, token ou dado de cliente no log.
import postgres from 'npm:postgres@3.4.5';
import { createRemoteJWKSet, jwtVerify } from 'npm:jose@5.9.6';

const ORIGENS = ['https://rota.distribuidoraog.com.br', 'https://alvarodyego.github.io'];
const origemAceita = (req: Request) => ORIGENS.find((o) => o === req.headers.get('origin')) ?? ORIGENS[0];
const ROBO = 'alvarodyego/rotacerta-googledrive';
const GITHUB = 'https://token.actions.githubusercontent.com';
const chavesGithub = createRemoteJWKSet(new URL(GITHUB + '/.well-known/jwks'));
const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 3, idle_timeout: 20 });
const FIRESTORE = 'https://firestore.googleapis.com/v1/projects/rotacertaog/databases/(default)/documents:runQuery';

const GRUPO = /^((guarai|araguatins)\/)?(historico\/\d{4}-\d\d-\d\d\/)?$/;
const CAMINHO = /^((?:guarai|araguatins)\/)?(?:historico\/\d{4}-\d\d-\d\d\/)?(?:(index|painel|vendas|analista|admin)\.html|(rotas)\/[^/]{1,120}\.html)$/;
const DIA_BANCO = /^\d{4}-\d\d-\d\d(_3675|_2737)?$/;
const MAX_PAGINAS = 60;
// Quem recebe cada tela. O analista le o painel para juntar devolucoes das tres revendas.
const MOTORISTA = ['motorista', 'controlador', 'analista', 'adm', 'livre'];
const PODE: Record<string, string[]> = {
  index: MOTORISTA, rotas: MOTORISTA,
  painel: ['controlador', 'analista', 'adm'], vendas: ['supervisor', 'controlador', 'adm'],
  analista: ['analista', 'adm'], admin: ['adm'],
};
// Iguais as de docs/acesso.js.
const REVENDA_DO_SUPERVISOR: Record<string, string> = { 100: '', 400: '', 200: 'guarai/', 300: 'araguatins/' };
const PLACA_DO_CODIGO: Record<string, string> = { 799: 'OLL-3030' };

class Recusa extends Error {
  constructor(public status: number, mensagem: string) { super(mensagem); }
}

async function resumo(t: string): Promise<string> {
  const b = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// ---- robo ----
async function soRobo(identidade: unknown) {
  try {
    const { payload } = await jwtVerify(String(identidade), chavesGithub, { issuer: GITHUB, audience: 'rota-certa-banco' });
    if (payload.repository === ROBO && payload.ref === 'refs/heads/main') return;
  } catch { /* recusa abaixo */ }
  throw new Recusa(401, 'Não autorizado.');
}

async function gravar(p: any) {
  const { grupo, paginas } = p;
  if (typeof grupo !== 'string' || !GRUPO.test(grupo) || !Array.isArray(paginas) || !paginas.length || paginas.length > 300 ||
      !paginas.every((x: any) => typeof x?.caminho === 'string' && CAMINHO.test(x.caminho) && x.caminho.startsWith(grupo) &&
        /^(rotas\/)?[^/]+$/.test(x.caminho.slice(grupo.length)) && typeof x.conteudo === 'string' && x.conteudo && DIA_BANCO.test(x.dia_banco))) {
    throw new Recusa(400, 'Pedido inválido.');
  }
  // O grupo inteiro de uma vez: ninguem pega lista nova com rota velha.
  await sql.begin(async (tx: any) => {
    await tx`delete from acesso.paginas where grupo = ${grupo}`;
    await tx`insert into acesso.paginas (caminho, grupo, dia_banco, conteudo, partes, rota)
      select caminho, ${grupo}, dia_banco, conteudo, partes, rota
      from jsonb_to_recordset(${tx.json(paginas)}::jsonb) as x(caminho text, dia_banco text, conteudo text, partes jsonb, rota jsonb)`;
  });
  return { gravadas: paginas.length };
}

async function devolver(grupo: unknown) {
  if (typeof grupo !== 'string' || !GRUPO.test(grupo)) throw new Recusa(400, 'Pedido inválido.');
  const linhas = await sql`select * from acesso.paginas where grupo = ${grupo}`;
  return { paginas: Object.fromEntries(linhas.map((l: any) => [l.caminho, montar(l, l.partes?.itens)])) };
}

// ---- quem pede ----
type Eu = { codigo: string; perfil: string };

// Os acessos que o pedido traz: o individual e, enquanto valer, a senha antiga da gestao.
async function acessos(p: any): Promise<Eu[]> {
  const chave = async (v: unknown) => typeof v === 'string' && v ? await resumo(v.trim().slice(0, 100)) : '';
  const [individual, antiga] = [await chave(p.sessao), await chave(p.antiga)];
  const [c] = await sql`select exigir_motorista, exigir_gestao,
      (select jsonb_build_object('codigo', u.codigo, 'perfil', u.perfil) from acesso.sessoes s join acesso.usuarios u using (codigo)
        where s.resumo = ${individual} and s.expira_em > now() and u.ativo) as eu,
      (select documento from acesso.sessoes_antigas where resumo = ${antiga} and expira_em > now()) as documento
    from acesso.config`;
  const meus: Eu[] = [];
  if (c.eu) meus.push(c.eu);
  if (c.documento && !c.exigir_gestao) meus.push({ codigo: '', perfil: c.documento === 'admin' ? 'adm' : 'analista' });
  if (!meus.length && !c.exigir_motorista) meus.push({ codigo: '', perfil: 'livre' });
  if (!meus.length) throw new Recusa(401, 'Entre de novo.');
  return meus;
}

// ---- trocas de motorista e de placa, e exclusoes, feitas no painel ----
type Ajustes = { excluidas: Set<string>; trocas: Map<string, any> };
const guardados = new Map<string, { em: number; ajustes: Ajustes }>();

async function ajustesDe(dias: string[]): Promise<Map<string, Ajustes>> {
  const faltam = dias.filter((d) => !(Date.now() - (guardados.get(d)?.em ?? 0) < 20000));
  const novo = new Map<string, Ajustes>();
  for (let i = 0; i < faltam.length; i += 30) {
    const parte = faltam.slice(i, i + 30);
    try {
      const r = await fetch(FIRESTORE, { method: 'POST', headers: { 'content-type': 'application/json' }, signal: AbortSignal.timeout(4000),
        body: JSON.stringify({ structuredQuery: { from: [{ collectionId: 'ajustes_rotas' }], where: { fieldFilter: {
          field: { fieldPath: 'data' }, op: 'IN', value: { arrayValue: { values: parte.map((d) => ({ stringValue: d })) } } } } } }) });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const linhas = await r.json();
      parte.forEach((d) => novo.set(d, { excluidas: new Set(), trocas: new Map() }));
      for (const { document } of linhas) {
        if (!document) continue;
        const f = document.fields ?? {}, t = (c: string) => String(f[c]?.stringValue ?? f[c]?.integerValue ?? '');
        const do_dia = novo.get(t('data'));
        if (!do_dia) continue;
        if (f.excluida?.booleanValue) do_dia.excluidas.add(t('rota_id'));
        else do_dia.trocas.set(t('rota_id'), { motorista: t('motorista_numero'), placa: t('veiculo') });
      }
    } catch (e) {
      // Sem as trocas vale o motorista que veio nos Pedidos: melhor do que nenhuma rota.
      console.error('trocas do painel nao lidas', (e as Error)?.name);
    }
  }
  if (guardados.size > 500) guardados.clear();
  novo.forEach((ajustes, d) => guardados.set(d, { em: Date.now(), ajustes }));
  return new Map(dias.map((d) => [d, novo.get(d) ?? guardados.get(d)?.ajustes ?? { excluidas: new Set(), trocas: new Map() }]));
}

const comTraco = (codigo: string) => codigo.slice(0, 3) + '-' + codigo.slice(3);
function ehDele(codigo: string, rota: any, a: Ajustes): boolean {
  const troca = a.trocas.get(rota.id) ?? {};
  const placa = String(troca.placa || rota.placa || ''), motorista = String(troca.motorista || rota.motorista || '');
  if (/^[A-Z]{3}\d[A-Z\d]\d{2}$/.test(codigo)) return placa === comTraco(codigo);
  return motorista === codigo || (!!PLACA_DO_CODIGO[codigo] && placa === PLACA_DO_CODIGO[codigo]);
}

// A lista vai ao banco em partes, para o motorista receber so' a dele.
function montar(l: any, itens: any[] | undefined, comAvisos = true): string {
  if (!l.partes) return l.conteudo;
  return l.conteudo.replace('<!--AVISOS-->', () => comAvisos ? l.partes.avisos : '')
    .replace('<!--ITENS-->', () => (itens ?? []).map((i) => i.html).join('\n    '));
}

async function ler(p: any) {
  const pedidas = Array.isArray(p.paginas) ? p.paginas.slice(0, MAX_PAGINAS) : [];
  if (!pedidas.length || !pedidas.every((x: any) => typeof x?.c === 'string' && CAMINHO.test(x.c))) throw new Recusa(400, 'Pedido inválido.');
  const meus = await acessos(p);
  const linhas = new Map((await sql`select caminho, dia_banco, conteudo, partes, rota from acesso.paginas
    where caminho = any(${pedidas.map((x: any) => x.c)})`).map((l: any) => [l.caminho, l]));
  const soMotorista = meus.every((m) => m.perfil === 'motorista');
  const ajustes = soMotorista ? await ajustesDe([...new Set([...linhas.values()].map((l: any) => l.dia_banco as string))]) : new Map();

  const paginas: Record<string, unknown> = {};
  for (const { c, r } of pedidas) {
    const [, pasta = '', nome, rotas] = c.match(CAMINHO)!;
    const eu = meus.filter((m) => PODE[nome ?? rotas].includes(m.perfil) &&
      !(m.perfil === 'supervisor' && (REVENDA_DO_SUPERVISOR[m.codigo] ?? pasta) !== pasta))
      .sort((a, b) => Number(a.perfil === 'motorista') - Number(b.perfil === 'motorista'))[0];
    const l = linhas.get(c);
    if (!eu) { paginas[c] = { status: 403 }; continue; }
    if (!l) { paginas[c] = { status: 404 }; continue; }
    let html;
    if (eu.perfil === 'motorista') {
      const a = ajustes.get(l.dia_banco)!;
      if (l.rota && !ehDele(eu.codigo, l.rota, a)) { paginas[c] = { status: 403 }; continue; }
      html = montar(l, l.partes?.itens.filter((i: any) => ehDele(eu.codigo, i.rota, a) && !a.excluidas.has('excluida_' + i.rota.exclusao)), false);
    } else html = montar(l, l.partes?.itens);
    const marca = (await resumo(html)).slice(0, 16);
    paginas[c] = marca === r ? { status: 304 } : { status: 200, html, r: marca };
  }
  return { paginas };
}

Deno.serve(async (req: Request) => {
  const headers = {
    'Access-Control-Allow-Origin': origemAceita(req), 'Vary': 'Origin', 'Access-Control-Allow-Headers': 'content-type',
    'Access-Control-Allow-Methods': 'POST', 'Access-Control-Max-Age': '86400',
    'Content-Type': 'application/json', 'Cache-Control': 'no-store',
  };
  const responde = (dados: unknown, status = 200) => new Response(JSON.stringify(dados), { status, headers });
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers });
  if (req.method !== 'POST') return responde({ erro: 'metodo' }, 405);
  try {
    const p = await req.json().catch(() => null) ?? {};
    if (!p.github) return responde(await ler(p));
    await soRobo(p.github);
    return responde(p.paginas ? await gravar(p) : await devolver(p.grupo));
  } catch (e) {
    if (e instanceof Recusa) return responde({ erro: e.message }, e.status);
    console.error('erro interno', (e as any)?.code ?? (e as Error)?.name);
    return responde({ erro: 'O serviço não respondeu. Tente de novo.' }, 500);
  }
});
