import pathlib
from datetime import UTC, date, datetime

import pytest

from engine.group.parse import SessionExpired
from engine.jobs.group_sync import declare_x2, run
from tests.jobs.fakes import FakeGroupRepo

FIX = pathlib.Path(__file__).parents[1] / "group" / "fixtures"
EXPECTED = {"LeMaritime", "Tirouze", "sowbiba", "Flavablazer", "fafane", "Obskurt"}
LINKS = {"LeMaritime": 33692, "Tirouze": 2, "sowbiba": 3, "Flavablazer": 4, "fafane": 5, "Obskurt": 6}
NOW = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)  # 9h Paris

PLAYERS = [
    {"id": 10, "name": "Darius Acuff Jr.", "team": "SAC", "position": "G"},
    {"id": 11, "name": "Anthony Davis", "team": "WAS", "position": "F"},
    {"id": 12, "name": "Cooper Flagg", "team": "DAL", "position": "F"},
    {"id": 13, "name": "Jalen Johnson", "team": "ATL", "position": "F"},
    {"id": 14, "name": "Scottie Barnes", "team": "TOR", "position": "F"},
]
GAMES = [
    {"id": "g13", "date": "2026-12-13", "home_team": "SAC", "away_team": "UTA", "game_type": "regular"},
    {"id": "g12", "date": "2026-12-12", "home_team": "WAS", "away_team": "BOS", "game_type": "regular"},
]


# Fiche par défaut sans x2 (la fixture en a un le 08/12, testé à part).
FICHE = (FIX / "member_fiche.txt").read_text().replace("48 x2", "48")


LAST = {2: "Zion Williamson 31", 3: "Alperen Sengun 35", 4: "Cooper Flagg 0", 6: "Alperen Sengun 35"}


class FakePages:
    def __init__(self, general=None, fiche=None, no_decks=False):
        self.no_decks = no_decks
        self.general = general if general is not None else (FIX / "team_general.txt").read_text()
        self.fiche_text = fiche if fiche is not None else FICHE

    def team(self, tab):
        if tab == "month":
            return (FIX / "team_month.txt").read_text(), LINKS
        if tab in ("deck_current", "deck_previous"):
            if self.no_decks:
                raise LookupError(tab)
            return (FIX / f"team_{tab}.txt").read_text(), LINKS
        return self.general, LINKS

    def fiche(self, tt_id):
        # Fiche par défaut cohérente avec le dernier pick de chaque membre sur la page Général.
        if self.fiche_text is FICHE and tt_id in LAST:
            return FICHE.replace("Darius Acuff Jr. 54", LAST[tt_id], 1)
        return self.fiche_text


def _repo():
    return FakeGroupRepo(players=PLAYERS, games=GAMES)


def test_run_ecrit_membres_picks_snapshots():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    assert len(repo.group_members) == 6
    assert repo.group_members[3]["is_me"] is True
    assert len(repo.group_picks) == 6 * 5
    assert len(repo.group_snapshots) == 6
    p = repo.group_picks[(33692, "2026-12-13")]
    assert (p["player_name_tt"], p["player_id"], p["score"], p["game_id"]) == ("Darius Acuff Jr.", 10, 54, "g13")
    snap = next(s for s in repo.group_snapshots if s["tt_id"] == 3)
    assert (snap["season_total"], snap["month_total"], snap["best_picks"]) == (1941, 524, 2)


def test_session_expiree_n_ecrit_rien():
    repo = _repo()
    with pytest.raises(SessionExpired):
        run(repo, FakePages(general="Connexion\nMot de passe"), NOW, EXPECTED)
    assert not repo.group_members and not repo.group_picks and not repo.group_snapshots


def test_joueur_inconnu_avertit_sans_echouer():
    repo = _repo()
    fiche = FICHE.replace("Scottie Barnes", "Zzyzx Inconnu")
    res = run(repo, FakePages(fiche=fiche), NOW, EXPECTED)
    assert repo.group_picks[(33692, "2026-12-07")]["player_id"] is None
    assert any("Zzyzx Inconnu" in w for w in res.warnings)


def test_score_corrige_met_a_jour():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    fiche = FICHE.replace("Anthony Davis 29", "Anthony Davis 33")
    run(repo, FakePages(fiche=fiche), NOW, EXPECTED)
    assert repo.group_picks[(33692, "2026-12-12")]["score"] == 33
    assert len(repo.group_picks) == 30


def test_x2_lu_a_minuit_marque_le_mois():
    repo = _repo()
    fiche = FICHE.replace("Darius Acuff Jr. 54", "Darius Acuff Jr.")
    general = (FIX / "team_general.txt").read_text().replace("Darius Acuff Jr. (54 pts)\n+221", "Darius Acuff Jr. (0*2)\n+221")
    run(repo, FakePages(general=general, fiche=fiche), datetime(2026, 12, 13, 23, 10, tzinfo=UTC), EXPECTED)
    p = repo.group_picks[(33692, "2026-12-13")]
    assert p["is_x2"] is True and p["score"] is None
    assert repo.group_x2[(33692, "2026-12-01")]["status"] == "used"
    assert repo.group_x2[(33692, "2026-12-01")]["source"] == "read"


def test_declare_x2():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    declare_x2(repo, date(2026, 12, 1), {"Tirouze": "probable"})
    assert repo.group_x2[(2, "2026-12-01")] | {} == {**repo.group_x2[(2, "2026-12-01")],
                                                       "status": "probable", "source": "declared"}


def test_declaration_respectee_au_releve_suivant():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    declare_x2(repo, date(2026, 12, 1), {"Tirouze": "probable"})
    run(repo, FakePages(), NOW, EXPECTED)
    assert (repo.group_x2[(2, "2026-12-01")]["status"], repo.group_x2[(2, "2026-12-01")]["source"]) == ("probable", "declared")


def test_x2_de_la_fiche():
    repo = _repo()
    run(repo, FakePages(fiche=(FIX / "member_fiche.txt").read_text()), NOW, EXPECTED)
    p = repo.group_picks[(33692, "2026-12-08")]
    assert (p["score"], p["is_x2"]) == (48, True)


def test_controle_x2_au_releve_du_matin():
    repo = _repo()
    run(repo, FakePages(), datetime(2026, 12, 13, 8, 0, tzinfo=UTC), EXPECTED)
    # Total de LeMaritime +54 la veille au soir (Acuff 54, sans x2) : cohérent.
    general = (FIX / "team_general.txt").read_text()
    ok = general.replace("1 997 pts", "2 051 pts")
    res = run(repo, FakePages(general=ok), datetime(2026, 12, 14, 8, 0, tzinfo=UTC), EXPECTED, check=True)
    assert not any("LeMaritime" in w for w in res.warnings)
    # Total +108 alors que la page dit 54 sans x2 : avertissement.
    repo = _repo()
    run(repo, FakePages(), datetime(2026, 12, 13, 8, 0, tzinfo=UTC), EXPECTED)
    bad = general.replace("1 997 pts", "2 105 pts")
    res = run(repo, FakePages(general=bad), datetime(2026, 12, 14, 8, 0, tzinfo=UTC), EXPECTED, check=True)
    assert any("LeMaritime" in w and "incohérent" in w for w in res.warnings)


# --- corrections de la revue finale ----------------------------------------
MIDNIGHT = datetime(2026, 12, 13, 23, 10, tzinfo=UTC)  # 00h10 Paris le 14/12


def test_x2_releve_apres_declaration_utilise_avertit():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    declare_x2(repo, date(2026, 12, 1), {"LeMaritime": "used"})
    general = (FIX / "team_general.txt").read_text().replace("Darius Acuff Jr. (54 pts)", "Darius Acuff Jr. (54*2)")
    res = run(repo, FakePages(general=general), NOW, EXPECTED)
    assert any("LeMaritime" in w and "deuxième x2" in w for w in res.warnings)


def test_zero_de_la_fiche_avant_7h_non_note():
    repo = _repo()
    fiche = FICHE.replace("Darius Acuff Jr. 54", "Darius Acuff Jr. 0")
    general = (FIX / "team_general.txt").read_text().replace("Darius Acuff Jr. (54 pts)\n+221", "Darius Acuff Jr. (0 pts)\n+221")
    run(repo, FakePages(general=general, fiche=fiche), MIDNIGHT, EXPECTED)
    assert repo.group_picks[(33692, "2026-12-13")]["score"] is None


def test_fiche_en_retard_cree_le_pick_depuis_la_page_generale():
    repo = _repo()
    fiche = FICHE.replace("13-12-2026 Darius Acuff Jr. 54\n", "")
    general = (FIX / "team_general.txt").read_text().replace("Darius Acuff Jr. (54 pts)\n+221", "Darius Acuff Jr. (0*2)\n+221")
    res = run(repo, FakePages(general=general, fiche=fiche), MIDNIGHT, EXPECTED)
    p = repo.group_picks[(33692, "2026-12-13")]
    assert (p["player_name_tt"], p["is_x2"], p["score"]) == ("Darius Acuff Jr.", True, None)
    assert any("LeMaritime" in w and "fiche" in w for w in res.warnings)


def test_pas_de_controle_x2_sans_soiree_hier():
    repo = _repo()
    run(repo, FakePages(), datetime(2026, 12, 14, 8, 0, tzinfo=UTC), EXPECTED)
    # 25/12-like : pas de nouvelle soirée, totaux inchangés, dernier pick = le 13/12.
    res = run(repo, FakePages(), datetime(2026, 12, 15, 8, 0, tzinfo=UTC), EXPECTED, check=True)
    assert not any("incohérent" in w for w in res.warnings)


class NoMonthPages(FakePages):
    def team(self, tab):
        if tab == "month":
            raise TimeoutError("onglet du mois introuvable")
        return super().team(tab)


def test_onglet_du_mois_absent_avertit_et_continue():
    repo = _repo()
    res = run(repo, NoMonthPages(), NOW, EXPECTED)
    assert len(repo.group_snapshots) == 6 and repo.group_snapshots[0]["month_total"] is None
    assert any("mois" in w for w in res.warnings)


def test_classements_des_decks_enregistres_par_numero():
    repo = _repo()
    run(repo, FakePages(), NOW, EXPECTED)
    d = repo.group_deck_totals
    assert d[(33692, "2026-27", 8)]["total"] == 223 and d[(33692, "2026-27", 8)]["best_picks"] == 1
    assert d[(3, "2026-27", 9)]["total"] == 0
    assert len(d) == 12


def test_onglets_deck_absents_avertissement_sans_echec():
    repo = _repo()
    res = run(repo, FakePages(no_decks=True), NOW, EXPECTED)
    assert not repo.group_deck_totals and len(repo.group_snapshots) == 6
    assert any("deck" in w.lower() for w in res.warnings)


def test_mon_x2_lu_dans_mes_picks_de_l_app():
    # x2 joué avant le début du relevé : seule la table picks de l'app le connaît.
    repo = FakeGroupRepo(players=PLAYERS, games=GAMES, picks=[
        {"id": 1, "player_id": 12, "date": "2026-12-03", "season": "2026-27", "is_x2": True},
        {"id": 2, "player_id": 13, "date": "2026-12-28", "season": "2026-27", "is_x2": True},  # prévu, pas joué
    ])
    run(repo, FakePages(), NOW, EXPECTED)
    assert repo.group_x2[(3, "2026-12-01")]["status"] == "used"


def test_mon_x2_prevu_plus_tard_ne_compte_pas():
    repo = FakeGroupRepo(players=PLAYERS, games=GAMES, picks=[
        {"id": 2, "player_id": 13, "date": "2026-12-28", "season": "2026-27", "is_x2": True}])
    run(repo, FakePages(), NOW, EXPECTED)
    assert repo.group_x2[(3, "2026-12-01")]["status"] == "unused"


def test_match_d_un_ancien_pick_apres_transfert():
    # Anthony Davis joue aujourd'hui pour LAL ; le 12/12 il était à WAS (game_logs).
    players = [p | {"team": "LAL"} if p["id"] == 11 else p for p in PLAYERS]
    games = GAMES + [{"id": "g12b", "date": "2026-12-12", "home_team": "LAL", "away_team": "PHX", "game_type": "regular"}]
    logs = [{"player_id": 11, "game_id": "g12", "date": "2026-12-12", "season": "2026-27", "team": "WAS"}]
    repo = FakeGroupRepo(players=players, games=games, logs=logs)
    run(repo, FakePages(), NOW, EXPECTED)
    assert repo.group_picks[(33692, "2026-12-12")]["game_id"] == "g12"


def test_mon_x2_declare_puis_lu_dans_l_app_sans_fausse_alerte():
    repo = FakeGroupRepo(players=PLAYERS, games=GAMES, picks=[
        {"id": 1, "player_id": 12, "date": "2026-12-03", "season": "2026-27", "is_x2": True}])
    run(repo, FakePages(), NOW, EXPECTED)
    repo.group_x2[(3, "2026-12-01")] = {"tt_id": 3, "month": "2026-12-01", "status": "used", "source": "declared"}
    res = run(repo, FakePages(), NOW, EXPECTED)
    assert not any("deuxième x2" in w for w in res.warnings)
