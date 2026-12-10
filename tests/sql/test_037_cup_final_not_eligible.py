"""037 — La finale NBA Cup n'est pas une soirée TTFL (R11, constaté le 10/12/2026)."""
import psycopg
import pytest


def _seed(pg):
    # Même soirée : un match de saison régulière (BOS-LAL) et la finale
    # NBA Cup (DEN-OKC). Seul le premier est éligible.
    pg.execute(
        "insert into players (id, name, team, position) values "
        "(1, 'Jokic', 'DEN', 'C'), (2, 'Tatum', 'BOS', 'F')"
    )
    pg.execute(
        "insert into games (id, date, home_team, away_team, game_type, season) values "
        "('0022600500', current_date + 1, 'BOS', 'LAL', 'regular', '2026-27'), "
        "('0062600001', current_date + 1, 'DEN', 'OKC', 'cup_final', '2026-27')"
    )
    pg.execute(
        "insert into nights (date, season, mode, n_eligible_games, closing_at) values "
        "(current_date + 1, '2026-27', 'regular', 1, now() + interval '1 day')"
    )


def test_pick_sur_la_finale_refuse(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        with pytest.raises(psycopg.errors.RaiseException, match="night_not_eligible:cup_final"):
            with pg.transaction():
                pg.execute("insert into picks (player_id, game_id, date) values (1, '0062600001', current_date + 1)")


def test_pick_sur_un_match_regular_accepte(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        pg.execute("insert into picks (player_id, game_id, date) values (2, '0022600500', current_date + 1)")
        assert pg.execute("select mode from picks where player_id = 2").fetchone() == ("regular",)


def test_player_calendar_ignore_la_finale(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        assert pg.execute(
            "select count(*) from player_calendar(1, current_date, current_date + 7)"
        ).fetchone() == (0,)
        assert pg.execute(
            "select count(*) from player_calendar(2, current_date, current_date + 7)"
        ).fetchone() == (1,)


def test_correct_pick_refuse_un_joueur_de_la_finale(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        with pytest.raises(psycopg.errors.RaiseException, match="player_not_in_game"):
            with pg.transaction():
                pg.execute("select correct_pick(current_date + 1, 1)")
        pg.execute("select correct_pick(current_date + 1, 2)")
        assert pg.execute("select game_id from picks where date = current_date + 1").fetchone() == ("0022600500",)
