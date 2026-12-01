create table if not exists glowleaf_docs (
  collection text not null,
  key        text not null,
  data       jsonb not null,
  updated_at timestamptz not null default now(),
  primary key (collection, key)
);
alter table glowleaf_docs enable row level security;   -- no policies: only the server's service-role key can read/write
