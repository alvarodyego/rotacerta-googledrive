// Senhas e acessos do Rota Certa. Roda no Supabase (projeto "Localizacao Caminhoes OG",
// funcao "acesso"); este arquivo e' a copia do que esta' no ar.
// A senha fica so' como resumo bcrypt: nem o gestor consegue ler, apenas trocar.
// Nenhuma senha, sessao ou convite pode ir para o log.
import postgres from 'npm:postgres@3.4.5';

const ORIGEM = 'https://alvarodyego.github.io';
const PERFIS = ['motorista', 'controlador', 'supervisor', 'analista', 'adm'];
const DIAS_SESSAO: Record<string, number> = { motorista: 180, controlador: 7, supervisor: 7, analista: 7, adm: 7 };
const ERROS_POR_ORIGEM = 5;   // mesmo codigo, mesma internet, em 15 minutos
const ERROS_POR_CODIGO = 30;  // mesmo codigo, de qualquer lugar
const ERROS_DA_ORIGEM = 60;   // a mesma internet tentando varios codigos
const HORAS_SENHA_ANTIGA = 12;
const ACESSOS_GUARDADOS = 30;
// No banco, o dia das outras revendas leva o codigo no fim (ver revendas.py).
const DIA = /^\d{4}-\d\d-\d\d(_3675|_2737)?$/;
const REVENDA_DO_SUPERVISOR: Record<string, string> = { '100': '', '400': '', '200': '_3675', '300': '_2737' };

const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 3, idle_timeout: 20 });

class Recusa extends Error {
  constructor(public status: number, mensagem: string) { super(mensagem); }
}

const texto = (v: unknown, max: number) => (typeof v === 'string' ? v.trim().slice(0, max) : '');
const codigoDe = (v: unknown) => texto(v, 40).toUpperCase().normalize('NFD').replace(/[^A-Z0-9]/g, '');

async function resumo(t: string): Promise<string> {
  const b = new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)));
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}
function segredo(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), (x) => x.toString(16).padStart(2, '0')).join('');
}
function sortear(letras: string, n: number): string {
  let s = '';
  while (s.length < n) {
    const x = crypto.getRandomValues(new Uint8Array(1))[0];
    if (x < 256 - (256 % letras.length)) s += letras[x % letras.length];
  }
  return s;
}
// O caminhao tambem entra, pela placa (pedido da empresa, 01/01/2027): o codigo
// e' a placa, e a senha padrao tambem.
const ehPlaca = (codigo: string, perfil: string) => perfil === 'motorista' && /^[A-Z]{3}\d[A-Z\d]\d{2}$/.test(codigo);
// A placa digitada como senha vale com ou sem traco, maiuscula ou minuscula.
const semTraco = (codigo: string, senha: string) => (codigoDe(senha) === codigo ? codigo : senha);
// Motorista digita na rua: so' numeros. Gestao: sem letras que se confundem.
const senhaNova = (codigo: string, perfil: string) =>
  ehPlaca(codigo, perfil) ? codigo : perfil === 'motorista' ? sortear('0123456789', 6) : sortear('abcdefghjkmnpqrstuvwxyz23456789', 10);

function conferirSenha(senha: unknown, perfil: string): string {
  const s = typeof senha === 'string' ? senha : '';
  const minimo = perfil === 'motorista' ? 6 : 8;
  if (s.length < minimo) throw new Recusa(400, `A senha precisa ter pelo menos ${minimo} caracteres.`);
  if (new TextEncoder().encode(s).length > 72) throw new Recusa(400, 'Senha longa demais.');
  if (/^(.)\1*$/.test(s) || '01234567890'.includes(s) || '09876543210'.includes(s)) {
    throw new Recusa(400, 'Senha fácil demais. Evite números repetidos ou em sequência.');
  }
  return s;
}

async function abrirSessao(u: any) {
  const sessao = segredo();
  const dias = DIAS_SESSAO[u.perfil];
  await sql`insert into acesso.sessoes (resumo, codigo, expira_em)
    values (${await resumo(sessao)}, ${u.codigo}, now() + ${dias} * interval '1 day')`;
  await sql`update acesso.usuarios set ultimo_acesso = now() where codigo = ${u.codigo}`;
  return { sessao, usuario: publico(u) };
}
const publico = (u: any) => ({ codigo: u.codigo, nome: u.nome, perfil: u.perfil, gestor: u.gestor, trocar: u.trocar_senha });

async function config() {
  const [c] = await sql`select exigir_motorista, exigir_gestao from acesso.config`;
  return { motorista: c.exigir_motorista, gestao: c.exigir_gestao };
}

// Conta a tentativa e recusa quem passou do limite. Devolve como apagar a conta depois do acerto.
async function contarTentativa(codigo: string, origem: string) {
  await sql`delete from acesso.tentativas where em < now() - interval '1 day'`;
  // A tentativa e' contada antes de conferir, para muitas ao mesmo tempo nao passarem do limite.
  const [t] = await sql`insert into acesso.tentativas (codigo, origem) values (${codigo}, ${origem}) returning id`;
  const [n] = await sql`select
      count(*) filter (where codigo = ${codigo} and origem = ${origem})::int as aqui,
      count(*) filter (where codigo = ${codigo})::int as codigo,
      count(*) filter (where origem = ${origem})::int as origem
    from acesso.tentativas where em > now() - interval '15 minutes'`;
  if (n.aqui > ERROS_POR_ORIGEM || n.codigo > ERROS_POR_CODIGO || n.origem > ERROS_DA_ORIGEM) {
    throw new Recusa(429, 'Muitas tentativas. Espere 15 minutos ou peça uma senha nova ao administrativo.');
  }
  return () => sql`delete from acesso.tentativas where id = ${t.id} or (codigo = ${codigo} and origem = ${origem})`;
}

async function entrar(p: any, origem: string) {
  const codigo = codigoDe(p.codigo);
  const senha = typeof p.senha === 'string' ? p.senha.slice(0, 200) : '';
  if (!codigo || !senha) throw new Recusa(400, 'Digite o código e a senha.');
  const acertou = await contarTentativa(codigo, origem);
  const digitada = ehPlaca(codigo, 'motorista') ? semTraco(codigo, senha) : senha;
  const [u] = await sql`select *, senha = extensions.crypt(${digitada}, senha) as confere
    from acesso.usuarios where codigo = ${codigo}`;
  if (!u || !u.confere) throw new Recusa(401, 'Código ou senha incorretos.');
  if (!u.ativo) throw new Recusa(403, 'Acesso bloqueado. Fale com o administrativo.');
  await acertou();
  await sql`delete from acesso.sessoes where expira_em < now()`;
  return await abrirSessao(u);
}

async function quem(sessao: unknown) {
  const s = texto(sessao, 100);
  if (!s) throw new Recusa(401, 'Entre de novo.');
  const [u] = await sql`select u.*, s.resumo, s.criada_em > now() - interval '12 hours' as recente
    from acesso.sessoes s join acesso.usuarios u using (codigo)
    where s.resumo = ${await resumo(s)} and s.expira_em > now() and u.ativo`;
  if (!u) throw new Recusa(401, 'Entre de novo.');
  return u;
}

// Quem entrou com a senha padrao da placa cria a do caminhao. So' serve para
// isso: depois de trocada, quem muda e' o gestor.
async function criarMinhaSenha(p: any) {
  const u = await quem(p.sessao);
  if (!u.trocar_senha) throw new Recusa(403, 'A senha só pode ser trocada pelo administrativo.');
  const senha = conferirSenha(p.senha, u.perfil);
  if (codigoDe(senha) === u.codigo) throw new Recusa(400, 'Escolha uma senha diferente da placa.');
  await sql.begin(async (tx: any) => {
    const feito = await tx`update acesso.usuarios set senha = extensions.crypt(${senha}, extensions.gen_salt('bf', 10)),
      senha_em = now(), trocar_senha = false where codigo = ${u.codigo} and trocar_senha returning codigo`;
    if (!feito.length) throw new Recusa(403, 'A senha deste caminhão já foi trocada. Entre de novo.');
    await tx`delete from acesso.sessoes where codigo = ${u.codigo} and resumo <> ${u.resumo}`;
    await tx`insert into acesso.registro (quem, acao, alvo) values (${u.codigo}, 'criou a própria senha', ${u.codigo})`;
  });
  return { usuario: publico({ ...u, trocar_senha: false }) };
}

// Senha unica da gestao, de antes das individuais. Ficava legivel no Firestore;
// aqui e' so' resumo. Deixa de valer quando a senha individual da gestao e' ligada.
async function entrarAntiga(p: any, origem: string) {
  const documento = p.documento === 'analista' ? 'analista' : 'admin';
  const senha = typeof p.senha === 'string' ? p.senha.slice(0, 200) : '';
  if (!senha) throw new Recusa(400, 'Digite a senha.');
  if ((await config()).gestao) throw new Recusa(403, 'Esta senha não vale mais. Entre com o seu código e a sua senha.');
  const acertou = await contarTentativa('*' + documento, origem);
  const [a] = await sql`select 1 from acesso.antigas
    where documento = ${documento} and senha = extensions.crypt(${senha}, senha)`;
  if (!a) throw new Recusa(401, 'Senha incorreta.');
  await acertou();
  await sql`delete from acesso.sessoes_antigas where expira_em < now()`;
  const sessao = segredo();
  await sql`insert into acesso.sessoes_antigas (resumo, documento, expira_em)
    values (${await resumo(sessao)}, ${documento}, now() + ${HORAS_SENHA_ANTIGA} * interval '1 hour')`;
  return { sessao };
}

// ---- ultima localizacao de cada motorista, de quando abre a rota ----
// Gravar e' aberto enquanto o motorista entrar sem senha; ler, so' a gestao.
async function gravarPosicao(p: any) {
  if ((await config()).motorista) await quem(p.sessao);
  const [lat, lon, precisao] = [p.lat, p.lon, p.precisao_m];
  const motorista = texto(p.numero_motorista, 10);
  const rota = texto(p.rota_id, 80);
  const chave = motorista || rota;
  const dia = texto(p.dia, 20);
  if (![lat, lon, precisao].every(Number.isFinite) || Math.abs(lat) > 90 || Math.abs(lon) > 180 || precisao < 0 ||
      !DIA.test(dia) || !/^[\w-]{1,80}$/.test(chave) || (motorista && !/^\d{1,6}$/.test(motorista))) {
    throw new Recusa(400, 'Pedido inválido.');
  }
  const aparelho = texto(p.aparelho, 200);
  const acesso = [{ em: new Date().toISOString(), data: dia.slice(0, 10), rota_id: rota, lat, lon, precisao_m: precisao, aparelho }];
  // Chave nova so' ate' um limite: ninguem enche o banco inventando rotas.
  await sql`insert into acesso.localizacao as l
      (chave, dia, rota_id, rotulo, numero_motorista, veiculo, lat, lon, precisao_m, aparelho, acessos, atualizado_em)
    select ${chave}, ${dia}, ${rota}, ${texto(p.rotulo, 80)}, ${motorista}, ${texto(p.veiculo, 20)}, ${lat}::float8, ${lon}::float8,
      ${precisao}::float8, ${aparelho}, ${sql.json(acesso)}::jsonb, now()
    where exists (select 1 from acesso.localizacao where chave = ${chave}) or (select count(*) from acesso.localizacao) < 1000
    on conflict (chave) do update set dia = excluded.dia, rota_id = excluded.rota_id, rotulo = excluded.rotulo,
      numero_motorista = excluded.numero_motorista, veiculo = excluded.veiculo, lat = excluded.lat, lon = excluded.lon,
      precisao_m = excluded.precisao_m, aparelho = excluded.aparelho, atualizado_em = excluded.atualizado_em,
      acessos = (select jsonb_agg(x.e order by x.o) from (
        select e, o from jsonb_array_elements(l.acessos || excluded.acessos) with ordinality as j(e, o)
        order by o desc limit ${ACESSOS_GUARDADOS}) x)`;
  return { ok: true };
}

async function lerPosicoes(p: any) {
  const dia = texto(p.dia, 20);
  if (!DIA.test(dia)) throw new Recusa(400, 'Pedido inválido.');
  const [antiga] = await sql`select 1 from acesso.sessoes_antigas
    where resumo = ${await resumo(texto(p.sessao, 100))} and documento = 'admin' and expira_em > now()`;
  if (!antiga || (await config()).gestao) {
    const eu = await quem(p.sessao);
    if (!['controlador', 'supervisor', 'adm'].includes(eu.perfil)) throw new Recusa(403, 'Este acesso não vê a localização.');
    if (eu.perfil === 'supervisor' && REVENDA_DO_SUPERVISOR[eu.codigo] !== dia.slice(10)) {
      throw new Recusa(403, 'Este acesso só vê a própria revenda.');
    }
  }
  return { posicoes: await sql`select chave, rota_id, rotulo, numero_motorista, veiculo, lat, lon, precisao_m, aparelho,
    acessos, atualizado_em from acesso.localizacao where dia = ${dia} order by chave` };
}

// Primeira senha do gestor, pelo link de uso unico.
async function ativar(p: any) {
  const chave = await resumo(texto(p.convite, 100));
  const [c] = await sql`select u.* from acesso.convites c join acesso.usuarios u using (codigo)
    where c.resumo = ${chave} and c.expira_em > now() and u.ativo`;
  if (!c) throw new Recusa(401, 'Este link já foi usado ou venceu. Peça um novo.');
  const senha = conferirSenha(p.senha, c.perfil);
  await sql.begin(async (tx: any) => {
    const usado = await tx`delete from acesso.convites where resumo = ${chave} returning resumo`;
    if (!usado.length) throw new Recusa(401, 'Este link já foi usado ou venceu. Peça um novo.');
    await tx`update acesso.usuarios set senha = extensions.crypt(${senha}, extensions.gen_salt('bf', 10)), senha_em = now() where codigo = ${c.codigo}`;
    await tx`delete from acesso.sessoes where codigo = ${c.codigo}`;
    await tx`insert into acesso.registro (quem, acao, alvo) values (${c.codigo}, 'criou a própria senha pelo link', ${c.codigo})`;
  });
  return await abrirSessao(c);
}

async function lista() {
  const usuarios = await sql`select codigo, nome, perfil, gestor, ativo, senha is not null as tem_senha, senha_em, ultimo_acesso,
      (select count(*)::int from acesso.sessoes s where s.codigo = u.codigo and s.expira_em > now()) as aparelhos
    from acesso.usuarios u order by array_position(array['adm','controlador','supervisor','analista','motorista'], perfil), codigo`;
  const registro = await sql`select em, quem, acao, alvo from acesso.registro order by id desc limit 30`;
  return { usuarios, registro, config: await config() };
}

async function gerir(eu: any, p: any) {
  const anotar = (tx: any, acao: string, alvo = '') =>
    tx`insert into acesso.registro (quem, acao, alvo) values (${eu.codigo}, ${acao}, ${alvo})`;
  const codigo = codigoDe(p.codigo);
  const alvo = async () => {
    const [u] = await sql`select * from acesso.usuarios where codigo = ${codigo}`;
    if (!u) throw new Recusa(404, 'Acesso não encontrado.');
    return u;
  };
  // A senha padrao da placa pede troca na primeira entrada, se a empresa quiser.
  const [{ trocar_placa }] = await sql`select trocar_placa from acesso.config`;
  const pedeTroca = (u: any, senha: string) => trocar_placa && ehPlaca(u.codigo, u.perfil) && senha === u.codigo;
  const gravarSenha = async (tx: any, u: any, senha: string) => {
    await tx`update acesso.usuarios set senha = extensions.crypt(${senha}, extensions.gen_salt('bf', 10)), senha_em = now(),
      trocar_senha = ${pedeTroca(u, senha)} where codigo = ${u.codigo}`;
    // Quem trocou a propria senha continua no aparelho em que esta'.
    await tx`delete from acesso.sessoes where codigo = ${u.codigo} and resumo <> ${eu.resumo}`;
    await tx`delete from acesso.tentativas where codigo = ${u.codigo}`;
    await anotar(tx, 'trocou a senha', u.codigo);
  };

  switch (p.acao) {
    case 'lista':
      return await lista();
    case 'salvar': {
      const nome = texto(p.nome, 60);
      if (!/^[A-Z0-9]{2,20}$/.test(codigo)) throw new Recusa(400, 'O código precisa ter de 2 a 20 letras ou números.');
      if (!PERFIS.includes(p.perfil)) throw new Recusa(400, 'Escolha o perfil.');
      if (p.novo) {
        const feito = await sql`insert into acesso.usuarios (codigo, nome, perfil) values (${codigo}, ${nome}, ${p.perfil})
          on conflict do nothing returning codigo`;
        if (!feito.length) throw new Recusa(409, 'Já existe um acesso com este código.');
        await anotar(sql, 'criou o acesso', codigo);
      } else {
        const u = await alvo();
        if (u.gestor && p.perfil !== 'adm') throw new Recusa(400, 'O gestor das senhas precisa continuar como ADM Geral.');
        const mudou = u.perfil !== p.perfil;
        await sql.begin(async (tx: any) => {
          await tx`update acesso.usuarios set nome = ${nome}, perfil = ${p.perfil} where codigo = ${codigo}`;
          // Perfil novo pede senha nova: a de motorista e' mais curta.
          if (mudou) {
            await tx`update acesso.usuarios set senha = null, senha_em = null, trocar_senha = false where codigo = ${codigo}`;
            await tx`delete from acesso.sessoes where codigo = ${codigo}`;
          }
          await anotar(tx, mudou ? 'mudou o perfil para ' + p.perfil : 'mudou o nome', codigo);
        });
      }
      return await lista();
    }
    case 'senha': {
      const u = await alvo();
      const senha = p.senha ? conferirSenha(ehPlaca(u.codigo, u.perfil) ? semTraco(u.codigo, String(p.senha)) : p.senha, u.perfil) : senhaNova(u.codigo, u.perfil);
      await sql.begin((tx: any) => gravarSenha(tx, u, senha));
      return { ...await lista(), senhas: [{ codigo: u.codigo, nome: u.nome, senha }] };
    }
    case 'gerar': { // todos os motoristas ativos que ainda nao tem senha
      const sem = await sql`select * from acesso.usuarios where perfil = 'motorista' and ativo and senha is null order by codigo limit 60`;
      const senhas = sem.map((u: any) => ({ codigo: u.codigo, nome: u.nome, senha: senhaNova(u.codigo, u.perfil) }));
      const linhas = senhas.map((s: any, i: number) => ({ ...s, trocar: pedeTroca(sem[i], s.senha) }));
      // Um comando so' para todos: um por vez passava do tempo de espera da tela.
      await sql.begin(async (tx: any) => {
        await tx`update acesso.usuarios u set senha = extensions.crypt(n.senha, extensions.gen_salt('bf', 10)), senha_em = now(), trocar_senha = n.trocar
          from jsonb_to_recordset(${tx.json(linhas)}::jsonb) as n(codigo text, senha text, trocar boolean) where u.codigo = n.codigo`;
        await anotar(tx, 'criou senha para ' + senhas.length + ' motoristas');
      });
      return { ...await lista(), senhas };
    }
    case 'bloquear': {
      const u = await alvo();
      if (u.gestor) throw new Recusa(400, 'O gestor das senhas não pode ser bloqueado.');
      const ativo = p.ativo === true;
      await sql.begin(async (tx: any) => {
        await tx`update acesso.usuarios set ativo = ${ativo} where codigo = ${codigo}`;
        if (!ativo) await tx`delete from acesso.sessoes where codigo = ${codigo}`;
        await anotar(tx, ativo ? 'liberou o acesso' : 'bloqueou o acesso', codigo);
      });
      return await lista();
    }
    case 'excluir': {
      const u = await alvo();
      if (u.gestor) throw new Recusa(400, 'O gestor das senhas não pode ser excluído.');
      await sql.begin(async (tx: any) => {
        await tx`delete from acesso.usuarios where codigo = ${codigo}`;
        await anotar(tx, 'excluiu o acesso', codigo);
      });
      return await lista();
    }
    case 'exigir': {
      const ligar = p.ligar === true;
      if (p.grupo === 'motorista') {
        if (ligar && !(await sql`select 1 from acesso.usuarios where perfil = 'motorista' and ativo and senha is not null limit 1`).length) {
          throw new Recusa(400, 'Crie as senhas dos motoristas antes de ligar.');
        }
        await sql`update acesso.config set exigir_motorista = ${ligar}`;
      } else if (p.grupo === 'gestao') {
        await sql`update acesso.config set exigir_gestao = ${ligar}`;
      } else throw new Recusa(400, 'Pedido inválido.');
      await anotar(sql, (ligar ? 'ligou' : 'desligou') + ' a senha individual', p.grupo === 'motorista' ? 'motoristas' : 'painéis da gestão');
      return await lista();
    }
  }
  throw new Recusa(400, 'Pedido inválido.');
}

Deno.serve(async (req: Request) => {
  const cabecalhos = {
    'Access-Control-Allow-Origin': ORIGEM,
    'Access-Control-Allow-Headers': 'content-type',
    'Access-Control-Allow-Methods': 'POST',
    'Access-Control-Max-Age': '86400',
    'Content-Type': 'application/json',
    'Cache-Control': 'no-store',
  };
  const responde = (dados: unknown, status = 200) => new Response(JSON.stringify(dados), { status, headers: cabecalhos });
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cabecalhos });
  if (req.method !== 'POST') return responde({ erro: 'metodo' }, 405);
  try {
    const p = await req.json().catch(() => null);
    if (!p || typeof p !== 'object') throw new Recusa(400, 'Pedido inválido.');
    // A internet de quem tenta entra so' como resumo.
    const origem = (await resumo((req.headers.get('x-forwarded-for') ?? '').split(',')[0].trim())).slice(0, 24);
    switch (p.acao) {
      case 'config': return responde({ config: await config() });
      case 'entrar': return responde(await entrar(p, origem));
      case 'antiga': return responde(await entrarAntiga(p, origem));
      case 'posicao': return responde(await gravarPosicao(p));
      case 'posicoes': return responde(await lerPosicoes(p));
      case 'ativar': return responde(await ativar(p));
      case 'minhaSenha': return responde(await criarMinhaSenha(p));
      case 'conferir': {
        const u = await quem(p.sessao);
        // Quem usa sempre nao precisa digitar de novo.
        await sql`update acesso.sessoes set expira_em = now() + ${DIAS_SESSAO[u.perfil]} * interval '1 day' where resumo = ${u.resumo}`;
        await sql`update acesso.usuarios set ultimo_acesso = now() where codigo = ${u.codigo}`;
        return responde({ usuario: publico(u), config: await config() });
      }
      case 'sair':
        await sql`delete from acesso.sessoes where resumo = ${await resumo(texto(p.sessao, 100))}`;
        return responde({ ok: true });
    }
    const eu = await quem(p.sessao);
    if (!eu.gestor) throw new Recusa(403, 'Só o gestor das senhas abre esta tela.');
    if (!eu.recente) throw new Recusa(401, 'Por segurança, entre de novo.');
    return responde(await gerir(eu, p));
  } catch (e) {
    if (e instanceof Recusa) return responde({ erro: e.message }, e.status);
    console.error('erro interno', (e as any)?.code ?? (e as Error)?.name);
    return responde({ erro: 'O serviço de senhas não respondeu. Tente de novo.' }, 500);
  }
});
