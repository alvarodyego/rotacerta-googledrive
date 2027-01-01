// Indices de devolucao do mes (por faturamento e por pedidos). O robo grava (identidade do GitHub, como na
// funcao "banco"); cada motorista le so' o proprio, com a sessao dele.
// Este arquivo e' a copia do que esta' no ar (Supabase, funcao "indices").
// Nada de sessao nem token no log.
import postgres from 'npm:postgres@3.4.5';
import { createRemoteJWKSet, jwtVerify } from 'npm:jose@5.9.6';

const ORIGENS = ['https://rota.distribuidoraog.com.br', 'https://alvarodyego.github.io'];
const origemAceita = (req: Request) => ORIGENS.find((o) => o === req.headers.get('origin')) ?? ORIGENS[0];
const ROBO = 'alvarodyego/rotacerta-googledrive';
const GITHUB = 'https://token.actions.githubusercontent.com';
const chavesGithub = createRemoteJWKSet(new URL(GITHUB + '/.well-known/jwks'));
const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 3, idle_timeout: 20 });
const MES = /^\d{4}-\d\d$/;

class Recusa extends Error {
  constructor(public status: number, mensagem: string) { super(mensagem); }
}

async function resumo(t: string): Promise<string> {
  const b = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

async function gravar(p: any) {
  let robo = false;
  try {
    const { payload } = await jwtVerify(String(p.github), chavesGithub, { issuer: GITHUB, audience: 'rota-certa-banco' });
    robo = payload.repository === ROBO && payload.ref === 'refs/heads/main';
  } catch { /* recusa abaixo */ }
  if (!robo) throw new Recusa(401, 'Não autorizado.');
  const linhas = Object.entries(p.indices ?? {}).flatMap(([mes, doMes]) =>
    Object.entries(doMes as Record<string, any>).map(([codigo, n]) => ({ mes, codigo, devolucao: n?.devolucao, pedidos: n?.pedidos, devolvidos: n?.devolvidos })));
  const inteiro = (n: unknown) => Number.isInteger(n) && (n as number) >= 0 && (n as number) < 1e6;
  if (linhas.length > 2000 || !linhas.every((l) => MES.test(l.mes) && /^[A-Z0-9]{1,20}$/.test(l.codigo) && Number.isFinite(l.devolucao) && Math.abs(l.devolucao) < 1000 && inteiro(l.pedidos) && inteiro(l.devolvidos))) {
    throw new Recusa(400, 'Pedido inválido.');
  }
  const meses = [...new Set(linhas.map((l) => l.mes))];
  // O mes inteiro de novo: quem saiu das cargas nao fica com numero velho.
  await sql.begin(async (tx: any) => {
    for (const mes of meses) await tx`delete from acesso.indices where mes = ${mes}`;
    if (linhas.length) await tx`insert into acesso.indices ${tx(linhas, 'mes', 'codigo', 'devolucao', 'pedidos', 'devolvidos')}`;
  });
  return { gravados: linhas.length };
}

async function ler(p: any) {
  const sessao = typeof p.sessao === 'string' ? p.sessao.trim().slice(0, 100) : '';
  if (!sessao || !MES.test(String(p.mes))) throw new Recusa(400, 'Pedido inválido.');
  const [u] = await sql`select u.codigo, i.devolucao::float8 as devolucao, i.pedidos, i.devolvidos
    from acesso.sessoes s join acesso.usuarios u using (codigo)
    left join acesso.indices i on i.codigo = u.codigo and i.mes = ${String(p.mes)}
    where s.resumo = ${await resumo(sessao)} and s.expira_em > now() and u.ativo and u.perfil = 'motorista'`;
  if (!u) throw new Recusa(401, 'Entre de novo.');
  return { devolucao: u.devolucao, pedidos: u.pedidos, devolvidos: u.devolvidos };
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
    return responde(p.github ? await gravar(p) : await ler(p));
  } catch (e) {
    if (e instanceof Recusa) return responde({ erro: e.message }, e.status);
    console.error('erro interno', (e as any)?.code ?? (e as Error)?.name);
    return responde({ erro: 'O serviço não respondeu. Tente de novo.' }, 500);
  }
});
