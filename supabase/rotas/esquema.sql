-- Paginas das rotas, entregues pela funcao "rotas" so' depois do login.
-- grupo = a pasta que o robo troca inteira: a tela inicial ('', 'guarai/') ou
-- um dia ('historico/2026-12-30/', 'guarai/historico/2026-12-30/').
create table if not exists acesso.paginas (
  caminho text primary key,
  grupo text not null,
  dia_banco text not null,
  conteudo text not null,
  partes jsonb,   -- so' na lista: { avisos, itens: [{ html, rota }] }
  rota jsonb,     -- so' na rota: { id, exclusao, placa, motorista }
  atualizado_em timestamptz not null default now()
);
create index if not exists paginas_grupo on acesso.paginas (grupo);
alter table acesso.paginas enable row level security;
