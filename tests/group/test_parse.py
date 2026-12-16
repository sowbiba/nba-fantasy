import pathlib
from datetime import date

import pytest

from engine.group.parse import (
    parse_deck_numbers,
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
    # format du 16/12 : « (brut*2=total pts) »
    for pick, score in (("Victor Wembanyama (0*2=0 pts)", 0), ("Victor Wembanyama (24*2=48 pts)", 24)):
        flava = parse_team_general(_txt("team_general.txt").replace("Cooper Flagg (0*2)", pick), LINKS)[3]
        assert (flava.last_pick_name, flava.last_pick_score, flava.last_pick_x2) == ("Victor Wembanyama", score, True)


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


def test_fiche_format_reel_du_14_12():
    # Texte réel (get_page_text, 14/12/2026) : une ligne par pick, colonne x2 vide.
    text = ("Decks joués\n5 derniers picks\nDate Joueur TTFL x2\n13-12-2026 Darius Acuff Jr. 54\n"
            "12-12-2026 Anthony Davis 29\n07-12-2026 Scottie Barnes 77 \n\nTab Context:\n")
    picks = parse_member_fiche(text)
    assert picks == [FichePick(date(2026, 12, 13), "Darius Acuff Jr.", 54, False),
                     FichePick(date(2026, 12, 12), "Anthony Davis", 29, False),
                     FichePick(date(2026, 12, 7), "Scottie Barnes", 77, False)]


def test_fiche_x2_marque_numerique():
    picks = parse_member_fiche("Date Joueur TTFL x2\n08-12-2026 Jalen Johnson 48 2\n")
    assert picks == [FichePick(date(2026, 12, 8), "Jalen Johnson", 48, True)]


def test_fiche_sans_score():
    text = "Date Joueur TTFL x2\n13-12-2026 Darius Acuff Jr.\n12-12-2026 Anthony Davis\n"
    picks = parse_member_fiche(text)
    assert picks == [FichePick(date(2026, 12, 13), "Darius Acuff Jr.", None, None),
                     FichePick(date(2026, 12, 12), "Anthony Davis", None, None)]


def test_page_connexion_session_expiree():
    with pytest.raises(SessionExpired):
        assert_team_page("Connexion\nMot de passe", MEMBERS)


def test_page_equipe_ok():
    assert_team_page(_txt("team_general.txt"), MEMBERS)


def test_numeros_des_decks_dans_l_ordre_des_onglets():
    assert parse_deck_numbers(_txt("team_deck_current.txt")) == [9, 8]
    assert parse_deck_numbers("Général\nDécembre\n") == []


def test_onglet_deck_lu_comme_le_mois():
    prev = parse_team_month(_txt("team_deck_previous.txt"))
    assert prev["LeMaritime"] == (223, 1) and prev["Obskurt"] == (136, 0) and len(prev) == 6
    cur = parse_team_month(_txt("team_deck_current.txt"))
    assert cur["sowbiba"] == (0, 0) and len(cur) == 6


def test_fiche_tabulations_et_espaces_multiples():
    text = "Date Joueur TTFL x2\n13-12-2026\tDarius Acuff Jr.\t54\n12-12-2026  Anthony Davis  29\n"
    assert [p.player_name for p in parse_member_fiche(text)] == ["Darius Acuff Jr.", "Anthony Davis"]
