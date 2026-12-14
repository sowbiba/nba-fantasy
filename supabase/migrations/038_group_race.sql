-- 038 — Course du groupe (spec 2026-12-14-course-du-groupe-design.md).
-- Picks, totaux et x2 des 6 membres de l'équipe TrashTalk #MNTBRLLS, relevés
-- chaque nuit par engine/jobs/group_sync.py. Données privées : clé service
-- uniquement (RLS activée sans policy, comme 028). Idempotente.

create table if not exists group_members (
  tt_id int primary key,
  pseudo text unique not null,
  is_me boolean not null default false
);

create table if not exists group_picks (
  tt_id int not null references group_members(tt_id),
  date date not null,
  player_id int references players(id),
  player_name_tt text not null,
  game_id text references games(id),
  score int,
  is_x2 boolean not null default false,
  seen_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (tt_id, date)
);

create table if not exists group_snapshots (
  id bigserial primary key,
  tt_id int not null references group_members(tt_id),
  taken_at timestamptz not null,
  season_total int not null,
  month_total int,
  best_picks int,
  national_rank int
);
create index if not exists group_snapshots_tt_taken on group_snapshots (tt_id, taken_at);

-- month = 1er du mois. status : x2 du mois utilisé / probable / non utilisé ;
-- source : déclaré par l'utilisateur ou relevé sur TrashTalk.
create table if not exists group_x2_month (
  tt_id int not null references group_members(tt_id),
  month date not null,
  status text not null check (status in ('used', 'probable', 'unused')),
  source text not null check (source in ('declared', 'read')),
  updated_at timestamptz not null default now(),
  primary key (tt_id, month)
);

alter table group_members enable row level security;
alter table group_picks enable row level security;
alter table group_snapshots enable row level security;
alter table group_x2_month enable row level security;

revoke all on group_members, group_picks, group_snapshots, group_x2_month from anon, authenticated;
revoke all on sequence group_snapshots_id_seq from anon, authenticated;
