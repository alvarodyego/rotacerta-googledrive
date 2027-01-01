-- Senhas e sessoes do Rota Certa (migracao "acesso_rota_certa"). O esquema
-- "acesso" nao e' exposto pela API: so' a funcao "acesso" le e grava.
create extension if not exists pgcrypto with schema extensions;
create schema acesso;
revoke all on schema acesso from public;

create table acesso.usuarios (
  codigo text primary key check (codigo ~ '^[A-Z0-9]{2,20}$'),
  nome text not null default '',
  perfil text not null check (perfil in ('motorista','controlador','supervisor','analista','adm')),
  gestor boolean not null default false,  -- quem abre o painel de senhas
  ativo boolean not null default true,
  senha text,                             -- resumo bcrypt; nulo = ainda sem senha
  senha_em timestamptz,
  ultimo_acesso timestamptz,
  criado_em timestamptz not null default now(),
  check (not gestor or perfil = 'adm')
);
create table acesso.sessoes (
  resumo text primary key,
  codigo text not null references acesso.usuarios on delete cascade,
  criada_em timestamptz not null default now(),
  expira_em timestamptz not null
);
create index on acesso.sessoes (codigo);
create table acesso.convites (
  resumo text primary key,
  codigo text not null references acesso.usuarios on delete cascade,
  expira_em timestamptz not null
);
create index on acesso.convites (codigo);
create table acesso.tentativas (
  id bigint generated always as identity primary key,
  codigo text not null,
  origem text not null,
  em timestamptz not null default now()
);
create index on acesso.tentativas (em);
create table acesso.config (
  id boolean primary key default true check (id),
  exigir_motorista boolean not null default false,
  exigir_gestao boolean not null default false
);
create table acesso.registro (
  id bigint generated always as identity primary key,
  em timestamptz not null default now(),
  quem text not null,
  acao text not null,
  alvo text not null default ''
);
alter table acesso.usuarios enable row level security;
alter table acesso.sessoes enable row level security;
alter table acesso.convites enable row level security;
alter table acesso.tentativas enable row level security;
alter table acesso.config enable row level security;
alter table acesso.registro enable row level security;
insert into acesso.config default values;

-- Migracao "acesso_localizacao_e_senha_antiga" (30/12/2026): o que saiu do
-- Firestore, que qualquer pessoa conseguia ler.
create table acesso.antigas (
  documento text primary key check (documento in ('admin', 'analista')),
  senha text not null  -- resumo bcrypt
);
create table acesso.sessoes_antigas (
  resumo text primary key,
  documento text not null references acesso.antigas on delete cascade,
  expira_em timestamptz not null
);
create table acesso.localizacao (
  chave text primary key,  -- motorista ou, sem ele, a rota
  dia text not null,
  rota_id text not null default '',
  rotulo text not null default '',
  numero_motorista text not null default '',
  veiculo text not null default '',
  lat float8 not null,
  lon float8 not null,
  precisao_m float8 not null,
  aparelho text not null default '',
  acessos jsonb not null default '[]',
  atualizado_em timestamptz not null default now()
);
create index on acesso.localizacao (dia);
alter table acesso.antigas enable row level security;
alter table acesso.sessoes_antigas enable row level security;
alter table acesso.localizacao enable row level security;

-- Migracao "acesso_pela_placa" (01/01/2027): o caminhao entra pela placa.
alter table acesso.usuarios add column trocar_senha boolean not null default false;  -- cria outra senha ao entrar
alter table acesso.config add column trocar_placa boolean not null default true;     -- a senha padrao da placa pede troca
