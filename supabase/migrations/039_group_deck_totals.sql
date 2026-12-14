-- 039 — Classements des decks de l'équipe TrashTalk (refonte de /course,
-- spec 2026-12-14-course-du-groupe-design.md). Lus sur les onglets « Deck N »
-- de la page équipe à chaque relevé (engine/jobs/group_sync.py) ; clé par
-- numéro de deck, qui repart à 1 chaque saison. Données privées : clé
-- service uniquement (RLS sans policy, comme 038). Idempotente.

create table if not exists group_deck_totals (
  tt_id int not null references group_members(tt_id),
  season text not null,
  deck_no int not null,
  total int not null,
  best_picks int,
  updated_at timestamptz not null default now(),
  primary key (tt_id, season, deck_no)
);

alter table group_deck_totals enable row level security;
revoke all on group_deck_totals from anon, authenticated;
