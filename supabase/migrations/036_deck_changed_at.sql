-- 036 — Date du dernier changement du deck (fausse alerte du 29/11/2026).
-- La vérification du deck (/api/reminders) comparait le deck au dernier
-- plan, même quand ce plan avait été calculé avant un changement du deck :
-- à 20h45 elle a proposé Harden le 01/12 « à la place de Mitchell » d'après
-- le plan de 20h30, alors que Mitchell venait d'être posé (20h34) et que le
-- plan de 20h45 le gardait. Le web ignore désormais plan et recos calculés
-- avant `deck_state.changed_at`.
-- Une seule ligne, mise à jour par trigger à chaque ajout, suppression ou
-- changement de joueur, de soirée ou de x2 d'un pick, quel que soit
-- l'auteur (app, script SQL). Le score d'un pick (actual_score) n'y touche
-- pas. Accès par la clé service uniquement. Idempotente.

create table if not exists deck_state (
  id smallint primary key default 1 check (id = 1),
  changed_at timestamptz not null default now()
);
alter table deck_state enable row level security;
insert into deck_state (id) values (1) on conflict (id) do nothing;

create or replace function touch_deck_state() returns trigger
language plpgsql as $$
begin
  update deck_state set changed_at = clock_timestamp() where id = 1;
  return null;
end $$;

drop trigger if exists picks_deck_changed_ins_del on picks;
create trigger picks_deck_changed_ins_del
  after insert or delete on picks
  for each statement execute function touch_deck_state();

drop trigger if exists picks_deck_changed_upd on picks;
create trigger picks_deck_changed_upd
  after update on picks
  for each row
  when (old.player_id is distinct from new.player_id
        or old.date is distinct from new.date
        or old.is_x2 is distinct from new.is_x2)
  execute function touch_deck_state();
