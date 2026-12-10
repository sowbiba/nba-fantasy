-- 037 — La finale NBA Cup n'est pas une soirée TTFL (R11).
-- Constaté le 10/12/2026 : le deck TrashTalk de la semaine 8 saute du 10/12
-- au 12/12, la finale du 11/12 n'est pas proposée (les demi-finales, typées
-- `regular`, l'étaient). Le type `cup_final` reste (game_type_of, 017) : le
-- match compte pour l'Elo et la liste des matchs, pas pour les picks.
-- Redéfinit les dernières versions de picks_validate (023), player_calendar
-- (021) et correct_pick (025) avec le filtre ('regular', 'playoffs'),
-- miroir de ELIGIBLE_TYPES (engine/rules/game_types.py). Idempotente.

create or replace function picks_validate() returns trigger
language plpgsql as $$
declare
  g record;
  v_team text;
  a record;
begin
  select * into g from games where id = new.game_id;
  if not found then
    raise exception 'game_not_found' using errcode = 'P0001';
  end if;
  if coalesce(g.game_type, 'unknown') not in ('regular', 'playoffs') then
    raise exception 'night_not_eligible:%', coalesce(g.game_type, 'unknown') using errcode = 'P0001';
  end if;
  if g.date <> new.date then
    raise exception 'date_mismatch' using errcode = 'P0001';
  end if;
  v_team := player_team_for_game(new.player_id, new.game_id);
  if v_team is distinct from g.home_team and v_team is distinct from g.away_team then
    raise exception 'player_not_in_game' using errcode = 'P0001';
  end if;

  new.mode := case when g.game_type = 'playoffs' then 'playoffs' else 'regular' end;
  new.season := g.season;

  select * into a
  from player_available_on(new.player_id, v_team, new.date, new.season, new.mode, new.id);
  if not a.ok then
    raise exception 'player_unavailable:%', a.reason
      using errcode = 'P0001', detail = coalesce(a.available_from::text, '');
  end if;
  return new;
end
$$;

-- Soirées où l'équipe du joueur joue, avec sa disponibilité (R3/R4/R5/R15).
create or replace function player_calendar(p_player_id int, p_from date, p_to date)
returns table (night date, closing_at timestamptz, game_id text, opponent text,
               is_home boolean, ok boolean, available_from date, reason text)
language sql stable as $$
  select n.date, n.closing_at, g.id,
         case when g.home_team = p.team then g.away_team else g.home_team end,
         g.home_team = p.team, a.ok, a.available_from, a.reason
  from players p
  join nights n on n.date between p_from and p_to
                and not n.is_phantom and n.n_eligible_games > 0
  join games g on g.date = n.date and p.team in (g.home_team, g.away_team)
              and g.game_type in ('regular', 'playoffs')
  cross join lateral player_available_on(p.id, p.team, n.date, n.season, n.mode, null) a
  where p.id = p_player_id
  order by n.date
$$;

create or replace function correct_pick(p_date date, p_player_id int) returns void
language plpgsql security definer set search_path = public as $$
declare
  v_game text;
  v_pick_id int;
begin
  perform set_config('ttfl.correction', 'on', true);
  if not exists (select 1 from nights n where n.date = p_date and not n.is_phantom and n.n_eligible_games > 0) then
    raise exception 'night_unknown' using errcode = 'P0001';
  end if;
  if p_player_id is null then
    delete from picks where date = p_date;
    return;
  end if;
  select g.id into v_game from games g
  where g.date = p_date and g.game_type in ('regular', 'playoffs')
    and player_team_for_game(p_player_id, g.id) in (g.home_team, g.away_team)
  limit 1;
  if v_game is null then
    raise exception 'player_not_in_game' using errcode = 'P0001';
  end if;
  select id into v_pick_id from picks where date = p_date;
  if v_pick_id is not null then
    -- On remplace le joueur : la seconde chance de ce pick (achetée par
    -- l'ancien joueur mis à zéro) ne suit pas — elle disparaît avec lui.
    delete from second_chances where pick_id = v_pick_id;
    update picks set player_id = p_player_id, game_id = v_game, actual_score = null where id = v_pick_id;
  else
    insert into picks (player_id, game_id, date) values (p_player_id, v_game, p_date);
  end if;
end
$$;
revoke execute on function correct_pick(date, int) from public;
revoke execute on function correct_pick(date, int) from anon, authenticated;
grant execute on function correct_pick(date, int) to service_role;
revoke execute on function player_calendar(int, date, date) from public, anon, authenticated;
grant execute on function player_calendar(int, date, date) to service_role;
