// Planilha do mes para analisar os motoristas. O robo grava (identidade do GitHub,
// como na funcao "banco"); so' adm e controlador baixam, com a sessao do painel.
// Este arquivo e' a copia do que esta' no ar (Supabase, funcao "relatorio").
// Nada de sessao, token ou dado de cliente no log.
import postgres from 'npm:postgres@3.4.5';
import { createRemoteJWKSet, jwtVerify } from 'npm:jose@5.9.6';

const ORIGENS = ['https://rota.distribuidoraog.com.br', 'https://alvarodyego.github.io'];
const origemAceita = (req: Request) => ORIGENS.find((o) => o === req.headers.get('origin')) ?? ORIGENS[0];
const ROBO = 'alvarodyego/rotacerta-googledrive';
const GITHUB = 'https://token.actions.githubusercontent.com';
const chavesGithub = createRemoteJWKSet(new URL(GITHUB + '/.well-known/jwks'));
const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 3, idle_timeout: 20 });
const MES = /^(0[1-9]|1[0-2])\d{4}$/;  // mmaaaa
const MAX_TEXTO = 8_000_000;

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
  // 'UEsD' = comeco de todo .xlsx
  if (!MES.test(String(p.mes)) || typeof p.arquivo !== 'string' || p.arquivo.length > MAX_TEXTO || !/^UEsD[A-Za-z0-9+/]+={0,2}$/.test(p.arquivo)) {
    throw new Recusa(400, 'Pedido inválido.');
  }
  await sql`insert into acesso.relatorios (mes, arquivo) values (${p.mes}, decode(${p.arquivo}, 'base64'))
    on conflict (mes) do update set arquivo = excluded.arquivo, atualizado_em = now()`;
  return { gravado: true };
}

async function ler(p: any) {
  if (!MES.test(String(p.mes))) throw new Recusa(400, 'Pedido inválido.');
  const chave = async (v: unknown) => typeof v === 'string' && v ? await resumo(v.trim().slice(0, 100)) : '';
  // A entrada individual ou, enquanto valer, a senha antiga da administracao.
  const [c] = await sql`select
      (select u.perfil from acesso.sessoes s join acesso.usuarios u using (codigo)
        where s.resumo = ${await chave(p.sessao)} and s.expira_em > now() and u.ativo) as perfil,
      exists (select from acesso.sessoes_antigas where resumo = ${await chave(p.antiga)} and expira_em > now()
        and documento = 'admin' and not exigir_gestao) as antiga
    from acesso.config`;
  if (!c.perfil && !c.antiga) throw new Recusa(401, 'Sua entrada venceu. Recarregue a página e entre de novo.');
  if (!c.antiga && !['adm', 'controlador'].includes(c.perfil)) throw new Recusa(403, 'O seu acesso não abre este relatório.');
  const [l] = await sql`select replace(encode(arquivo, 'base64'), E'\\n', '') as arquivo from acesso.relatorios where mes = ${p.mes}`;
  if (!l) throw new Recusa(404, 'O relatório deste mês ainda não foi gerado.');
  return { arquivo: l.arquivo };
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
