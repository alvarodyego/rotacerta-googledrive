-- Migracoes "acesso_indices" e "acesso_indices_pedidos" (01/01/2027): indices de devolucao por motorista
-- e mes. Nenhum valor em reais; quem calcula e' indice_devolucao.py.
create table acesso.indices (
  mes text not null check (mes ~ '^\d{4}-\d\d$'),
  codigo text not null check (codigo ~ '^[A-Z0-9]{1,20}$'),
  devolucao numeric(5,2) not null,  -- % do faturamento
  pedidos int not null,
  devolvidos int not null,
  atualizado_em timestamptz not null default now(),
  primary key (mes, codigo)
);
alter table acesso.indices enable row level security;
