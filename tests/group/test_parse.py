import pathlib
from datetime import date

import pytest

from engine.group.parse import (
    FichePick,
    SessionExpired,
    assert_team_page,
    parse_member_fiche,
    parse_team_general,
    parse_team_month,
)

FIX = pathlib.Path(__file__).parent / "fixtures"
MEMBERS = {"LeMaritime", "Tirouze", "sowbiba", "Flavablazer", "fafane", "Obskurt"}
LINKS = {"LeMaritime": 33692, "Tirouze": 2, "sowbiba": 3, "Flavablazer": 4, "fafane": 5, "Obskurt": 6}


def _txt(name):
    return (FIX / name).read_text()


def test_general_6_membres():
    rows = parse_team_general(_txt("team_general.txt"), LINKS)
    assert [r.pseudo for r in rows] == ["LeMaritime", "Tirouze", "sowbiba", "Flavablazer", "fafane", "Obskurt"]
    lm = rows[0]
    assert (lm.tt_id, lm.national_rank, lm.season_total) == (33692, 776, 1997)
    assert (lm.last_pick_name, lm.last_pick_score, lm.last_pick_x2) == ("Darius Acuff Jr.", 54, False)


def test_general_x2():
    flava = parse_team_general(_txt("team_general.txt"), LINKS)[3]
    assert (flava.last_pick_name, flava.last_pick_score, flava.last_pick_x2) == ("Cooper Flagg", 0, True)
    text = _txt("team_general.txt").replace("Cooper Flagg (0*2)", "Cooper Flagg (48*2)")
    flava = parse_team_general(text, LINKS)[3]
    assert (flava.last_pick_score, flava.last_pick_x2) == (48, True)


def test_general_espaces_insecables():
    text = _txt("team_general.txt").replace("1 997 pts", "1 997 pts").replace("1 972 pts", "1 972 pts")
    rows = parse_team_general(text, LINKS)
    assert (rows[0].season_total, rows[1].season_total) == (1997, 1972)


def test_month():
    m = parse_team_month(_txt("team_month.txt"))
    assert m["sowbiba"] == (524, 2)
    assert m["fafane"] == (404, 0)
    assert len(m) == 6


def test_fiche_5_picks():
    picks = parse_member_fiche(_txt("member_fiche.txt"))
    assert len(picks) == 5
    assert picks[0] == FichePick(date(2026, 12, 13), "Darius Acuff Jr.", 54, False)
    assert picks[3] == FichePick(date(2026, 12, 8), "Jalen Johnson", 48, True)
    assert [p.date for p in picks] == sorted((p.date for p in picks), reverse=True)


def test_fiche_sans_colonne_ttfl():
    text = "Date\nJoueur\nTTFL\n13-12-2026\nDarius Acuff Jr.\n12-12-2026\nAnthony Davis\n"
    picks = parse_member_fiche(text)
    assert picks == [FichePick(date(2026, 12, 13), "Darius Acuff Jr.", None, None),
                     FichePick(date(2026, 12, 12), "Anthony Davis", None, None)]


def test_page_connexion_session_expiree():
    with pytest.raises(SessionExpired):
        assert_team_page("Connexion\nMot de passe", MEMBERS)


def test_page_equipe_ok():
    assert_team_page(_txt("team_general.txt"), MEMBERS)
