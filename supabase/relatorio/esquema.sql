-- Migracao "acesso_relatorios" (01/01/2027): a planilha do mes para analisar os
-- motoristas, para a gestao baixar com a entrada do painel. Quem monta e'
-- registrar_paradas.py. Tem nome e endereco de cliente: so' sai pela funcao.
create table acesso.relatorios (
  mes text primary key check (mes ~ '^(0[1-9]|1[0-2])\d{4}$'),  -- mmaaaa
  arquivo bytea not null,
  atualizado_em timestamptz not null default now()
);
alter table acesso.relatorios enable row level security;
