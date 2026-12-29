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
