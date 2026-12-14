"""038 — Tables de la course du groupe : privées (clé service uniquement)."""
import psycopg
import pytest

from tests.sql.test_028_private import _rowcount_as_anon

TABLES = ["group_members", "group_picks", "group_snapshots", "group_x2_month"]


def _seed(pg):
    pg.execute("insert into players (id, name, team, position) values (1, 'Jokic', 'DEN', 'C')")
    pg.execute("insert into group_members (tt_id, pseudo, is_me) values (33692, 'LeMaritime', false)")
    pg.execute(
        "insert into group_picks (tt_id, date, player_id, player_name_tt, score, is_x2) values "
        "(33692, '2026-12-13', 1, 'Nikola Jokić', 54, false)"
    )
    pg.execute(
        "insert into group_snapshots (tt_id, taken_at, season_total, month_total, best_picks, national_rank) "
        "values (33692, now(), 1997, 518, 1, 776)"
    )
    pg.execute(
        "insert into group_x2_month (tt_id, month, status, source) values "
        "(33692, '2026-12-01', 'unused', 'declared')"
    )


def test_tables_privees_anon_refuse(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        for t in TABLES:
            assert _rowcount_as_anon(pg, f"select * from {t}") == 0, f"{t} lisible par anon"


def test_service_role_lit_les_tables(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        pg.execute("set local role service_role")
        try:
            for t in TABLES:
                assert len(pg.execute(f"select * from {t}").fetchall()) == 1, t
        finally:
            pg.execute("reset role")


def test_group_picks_upsert_unique(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        pg.execute(
            "insert into group_picks (tt_id, date, player_name_tt, score) values "
            "(33692, '2026-12-13', 'Nikola Jokić', 56) "
            "on conflict (tt_id, date) do update set score = excluded.score"
        )
        assert pg.execute("select count(*), max(score) from group_picks").fetchone() == (1, 56)


def test_x2_month_status_invalide_refuse(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        with pytest.raises(psycopg.errors.CheckViolation):
            with pg.transaction():
                pg.execute(
                    "insert into group_x2_month (tt_id, month, status, source) values "
                    "(33692, '2027-01-01', 'maybe', 'read')"
                )
