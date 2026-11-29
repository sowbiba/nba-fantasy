def _changed(pg):
    return pg.execute("select changed_at from deck_state where id = 1").fetchone()[0]


def _seed(pg):
    pg.execute("insert into players (id, name, team, position) values "
               "(1, 'Mitchell', 'CLE', 'G'), (2, 'Harden', 'CLE', 'G')")
    pg.execute("insert into games (id, date, home_team, away_team) values "
               "('0022600319', '2026-12-01', 'CLE', 'IND')")


def test_une_seule_ligne(pg):
    assert pg.execute("select count(*) from deck_state").fetchone()[0] == 1


def test_ajout_changement_suppression_datent_le_deck(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        t0 = _changed(pg)
        pg.execute("insert into picks (player_id, game_id, date) values (2, '0022600319', '2026-12-01')")
        t1 = _changed(pg)
        assert t1 > t0
        pg.execute("update picks set player_id = 1 where date = '2026-12-01'")
        t2 = _changed(pg)
        assert t2 > t1
        pg.execute("update picks set is_x2 = true where date = '2026-12-01'")
        t3 = _changed(pg)
        assert t3 > t2
        pg.execute("delete from picks where date = '2026-12-01'")
        assert _changed(pg) > t3


def test_le_score_ne_change_pas_le_deck(pg):
    with pg.transaction(force_rollback=True):
        _seed(pg)
        pg.execute("insert into picks (player_id, game_id, date) values (1, '0022600319', '2026-12-01')")
        t = _changed(pg)
        pg.execute("update picks set actual_score = 41 where date = '2026-12-01'")
        assert _changed(pg) == t
