// Entrada identificada no banco do Rota Certa (Firestore): troca a sessao da
// gestao, ou a identidade do robo no GitHub, por um token do Firebase com o
// perfil. Quem usa o perfil sao as regras (firestore.rules).
// Este arquivo e' a copia do que esta' no ar (Supabase, funcao "banco").
// O Secret FIREBASE_CONTA e' o JSON de uma conta de servico do projeto. Nada
// de token, sessao ou chave no log.
import postgres from 'npm:postgres@3.4.5';
import { createRemoteJWKSet, importPKCS8, jwtVerify, SignJWT } from 'npm:jose@5.9.6';

// Quem pode chamar o servico: o site (novo e antigo) e os paineis dentro do SharePoint.
const ORIGENS = ['https://rota.distribuidoraog.com.br', 'https://alvarodyego.github.io', 'https://distribuidoraog907.sharepoint.com'];
const origemAceita = (req: Request) => ORIGENS.find((o) => o === req.headers.get('origin')) ?? ORIGENS[0];
const ROBO = 'alvarodyego/rotacerta-googledrive';
const GITHUB = 'https://token.actions.githubusercontent.com';
const chavesGithub = createRemoteJWKSet(new URL(GITHUB + '/.well-known/jwks'));
const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 3, idle_timeout: 20 });

class Recusa extends Error {}

async function resumo(t: string): Promise<string> {
  const b = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// Mesmas sessoes da funcao "acesso".
async function daGestao(sessao: unknown): Promise<[string, string]> {
  if (typeof sessao !== 'string' || !sessao) throw new Recusa();
  const chave = await resumo(sessao.trim().slice(0, 100));
  const [u] = await sql`select u.codigo, u.perfil from acesso.sessoes s join acesso.usuarios u using (codigo)
    where s.resumo = ${chave} and s.expira_em > now() and u.ativo`;
  if (u) return [u.codigo, u.perfil];
  const [a] = await sql`select s.documento from acesso.sessoes_antigas s, acesso.config c
    where s.resumo = ${chave} and s.expira_em > now() and not c.exigir_gestao`;
  if (!a) throw new Recusa();
  return ['senha-antiga', a.documento === 'admin' ? 'adm' : 'analista'];
}

async function doRobo(identidade: unknown): Promise<[string, string]> {
  try {
    const { payload } = await jwtVerify(String(identidade), chavesGithub, { issuer: GITHUB, audience: 'rota-certa-banco' });
    if (payload.repository === ROBO && payload.ref === 'refs/heads/main') return ['robo', 'robo'];
  } catch { /* recusa abaixo */ }
  throw new Recusa();
}

async function emitir([codigo, perfil]: [string, string]) {
  const segredo = Deno.env.get('FIREBASE_CONTA');
  if (!segredo) return null;  // ainda nao ligado
  const conta = JSON.parse(segredo);
  return await new SignJWT({ uid: perfil + '-' + codigo, claims: { perfil } })
    .setProtectedHeader({ alg: 'RS256' }).setIssuer(conta.client_email).setSubject(conta.client_email)
    .setAudience('https://identitytoolkit.googleapis.com/google.identity.identitytoolkit.v1.IdentityToolkit')
    .setIssuedAt().setExpirationTime('10m').sign(await importPKCS8(conta.private_key, 'RS256'));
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
    return responde({ token: await emitir(p.github ? await doRobo(p.github) : await daGestao(p.sessao)) });
  } catch (e) {
    if (e instanceof Recusa) return responde({ erro: 'Entre de novo.' }, 401);
    console.error('erro interno', (e as any)?.code ?? (e as Error)?.name);
    return responde({ erro: 'O serviço não respondeu. Tente de novo.' }, 500);
  }
});
