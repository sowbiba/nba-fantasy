"""Entrées pures du moteur de décision (S6, défense, recent_logs, séries) :
extrait de `engine.jobs.daily_sync.run` pour être partagé avec le backtest.

Aucune I/O ici : tout ce qui est chargement (repo) ou écriture reste dans
`daily_sync.run` ; cette fonction ne fait que transformer des données déjà
en mémoire en `DecisionInputs`.
"""
from collections import defaultdict
from datetime import date

from engine.rules.availability import PickRow, SecondChance, SeriesRow
from engine.rules.calendar import Night
from engine.stats.availability_prob import HARD_OUT_STATUSES
from engine.stats.blowout import calibrate
from engine.stats.elo import (
    ABSENT_MIN_SHARE,
    EloParams,
    adjusted,
    as_date,
    expected_margin,
    ratings_before,
    START_RATING,
    team_shares,
)
from engine.stats.profile import GameLog, PlayerProfile, build_profile, prior_minutes, role_scales
from engine.stats.team_defense import defense_factors
from engine.strategy.config import BLOWOUT_ENABLED
from engine.strategy.regular import DecisionInputs

RECENT_LOGS_WINDOW = 5


def build_decision_inputs(
    *,
    today: date,
    players: dict[int, dict],
    games: list[dict],
    season_games: list[dict],
    logs: list[GameLog],
    season: str,
    prior: str,
    picks: list[PickRow],
    second_chances: list[SecondChance],
    series_rows: list[dict],
    nights: list[Night],
    blowout: bool = BLOWOUT_ENABLED,   # lu à l'import : monkeypatcher config ne change pas ce défaut, passer blowout=
    elo_params: EloParams = EloParams(),
) -> tuple[DecisionInputs, dict[int, PlayerProfile]]:
    """Profils (S6, role_scales), défense, recent_logs, lignes de séries :
    tout ce que daily_sync calculait entre le chargement des données et
    decide(). Pure : aucune I/O.

    `logs` = logs des saisons `season` et `prior` mélangés (séparés ici via
    `GameLog.season`). `games` = fenêtre de calendrier autour de `today`
    (devient `DecisionInputs.games`, tel quel). `season_games` = tous les
    matchs de `season` et `prior` (nécessaire à `defense_factors`, qui doit
    pouvoir retrouver n'importe quel match référencé par un log de la
    saison, pas seulement ceux de la fenêtre proche de `today`).

    `blowout` (facteur « écart de force », L3a §2) : si vrai, notes Elo
    d'avant `today` (`ratings_before`, aucun match de `today` ni après),
    écart attendu de chaque match de `games` (`DecisionInputs.expected_margins`)
    et modèle calibré sur les logs/matchs d'avant `today`
    (`DecisionInputs.blowout_model`, à passer explicitement à `decide`). Si
    faux, rien de tout cela n'est calculé : entrées identiques à avant L3a.
    """
    current_by_player: dict[int, list[GameLog]] = defaultdict(list)
    prior_by_player: dict[int, list[GameLog]] = defaultdict(list)
    for log in logs:
        (current_by_player if log.season == season else prior_by_player)[log.player_id].append(log)

    for pid, missed in absence_logs(current_by_player, players, season).items():
        current_by_player[pid].extend(missed)

    rosters: dict[str, list[int]] = defaultdict(list)
    for pid, p in players.items():
        if p.get("active", True):
            rosters[p["team"]].append(pid)
    scales = role_scales(prior_minutes([l for l in logs if l.season == prior]), rosters)
    profiles = {pid: build_profile(pid, current_by_player[pid], prior_by_player[pid], scales.get(p["team"], 1.0))
                for pid, p in players.items() if p.get("active", True)}

    games_by_id = {g["id"]: g for g in season_games}
    defense = defense_factors([l for l in logs if l.season == season], [l for l in logs if l.season == prior],
                              games_by_id, {pid: p.get("position", "F") for pid, p in players.items()})

    team_leaders, played_with = teammate_context(current_by_player, players, profiles)

    recent_logs = {pid: [{"minutes": l.minutes, "date": l.date}
                        for l in sorted(pid_logs, key=lambda l: l.date, reverse=True)[:RECENT_LOGS_WINDOW]]
                  for pid, pid_logs in current_by_player.items()}

    series = [SeriesRow(s["season"], s["round"], s["home_team"], s["away_team"],
                        s.get("home_wins") or 0, s.get("away_wins") or 0, s["status"]) for s in series_rows]

    margins: dict[str, float] = {}
    model = None
    if blowout:
        margins = expected_margins(today=today, players=players, games=games, season_games=season_games,
                                   logs=logs, p=elo_params)
        model = calibrate(logs, season_games, today, elo_params)

    inputs = DecisionInputs(today=today, nights=nights, games=games, players=players,
                            profiles=profiles, recent_logs=recent_logs, defense=defense,
                            picks=picks, second_chances=second_chances, series=series,
                            x2_used_months=frozenset((p.date.year, p.date.month) for p in picks
                                                     if p.is_x2 and p.mode == "regular"),
                            x2_used_players=frozenset(p.player_id for p in picks
                                                      if p.is_x2 and p.mode == "regular" and p.season == season),
                            expected_margins=margins, blowout_model=model,
                            team_leaders=team_leaders, played_with=played_with)
    return inputs, profiles


LEADERS_PER_TEAM = 1      # seul le n°1 compte : l'absence du n°2 n'a pas d'effet mesurable sur le n°1
SHARED_WINDOW = 10        # matchs récents du joueur où l'on regarde si le leader jouait
LEADER_MIN_GAMES = 5      # un leader se lit sur au moins 5 matchs joués cette saison


def teammate_context(current_by_player: dict[int, list[GameLog]], players: dict[int, dict],
                     profiles: dict[int, PlayerProfile]) -> tuple[dict[str, list[int]], dict[tuple[int, int], float]]:
    """Pour le bonus « coéquipier majeur absent » :
    - `team_leaders[équipe]` : le n°1 de l'équipe (projection de base) ;
    - `played_with[(joueur, leader)]` : part des `SHARED_WINDOW` derniers
      matchs JOUÉS par le joueur dans cette équipe où le leader jouait aussi.
      Si le leader manquait déjà ces matchs-là, le profil du joueur contient
      déjà l'effet : le bonus est réduit d'autant (pas de double compte)."""
    by_team: dict[str, list[int]] = defaultdict(list)
    for pid, p in players.items():
        prof = profiles.get(pid)
        if p.get("active", True) and p.get("team") and prof is not None and prof.games_current >= LEADER_MIN_GAMES:
            by_team[p["team"]].append(pid)
    leaders = {team: sorted(ids, key=lambda pid: profiles[pid].base, reverse=True)[:LEADERS_PER_TEAM]
               for team, ids in by_team.items()}
    played_games = {pid: {l.game_id for l in logs if l.minutes > 0} for pid, logs in current_by_player.items()}
    shared: dict[tuple[int, int], float] = {}
    for pid, p in players.items():
        team = p.get("team")
        recent = sorted((l for l in current_by_player.get(pid, []) if l.minutes > 0 and l.team == team),
                        key=lambda l: l.date, reverse=True)[:SHARED_WINDOW]
        if not recent:
            continue
        for lid in leaders.get(team, []):
            if lid != pid:
                shared[(pid, lid)] = sum(1 for l in recent if l.game_id in played_games.get(lid, ())) / len(recent)
    return leaders, shared


def absence_logs(current_by_player: dict[int, list[GameLog]], players: dict[int, dict],
                 season: str) -> dict[int, list[GameLog]]:
    """Matchs manqués, reconstruits : stats.nba.com ne renvoie que les
    joueurs entrés en jeu, donc une absence ne laisse aucun log et ni le
    motif DNP du soir ni le taux de présence ne la voyaient (cas Sabonis,
    2026-11 : recommandé n°2 un soir où il ne jouait pas).

    Pour chaque joueur actif, un log à 0 minute par match joué par son
    équipe ACTUELLE depuis son premier match avec elle et où il n'apparaît
    pas. Avant ce premier match (transfert, début de saison), rien : on ne
    sait pas s'il faisait partie de l'effectif."""
    team_games: dict[str, dict[date, str]] = defaultdict(dict)
    for pid_logs in current_by_player.values():
        for log in pid_logs:
            if log.team:
                team_games[log.team].setdefault(log.date, log.game_id)
    out: dict[int, list[GameLog]] = {}
    for pid, p in players.items():
        team = p.get("team")
        if not p.get("active", True) or not team:
            continue
        own = [l for l in current_by_player.get(pid, []) if l.team == team]
        if not own:
            continue
        first = min(l.date for l in own)
        seen = {l.date for l in current_by_player[pid]}
        missed = [GameLog(player_id=pid, game_id=gid, date=d, season=season, team=team, minutes=0, ttfl=0,
                          is_home=False)
                  for d, gid in team_games[team].items() if d > first and d not in seen]
        if missed:
            out[pid] = missed
    return out


def absent_shares(*, today: date, players: dict[int, dict], logs: list[GameLog]) -> dict[str, float]:
    """Part de production des absents (statut `HARD_OUT_STATUSES` ce soir)
    par équipe, calculée seulement pour les équipes ayant au moins un absent.
    Seuls les joueurs de rotation (part de production `team_shares` ≥
    `ABSENT_MIN_SHARE`) comptent — même seuil que `elo_report` (calibration),
    pour que la correction appliquée en production corresponde à celle
    mesurée par le rapport qui a choisi `elo_per_share` (sinon un joueur du
    fond de banc absent gonflerait la correction sans que ça n'ait jamais
    été calibré). En backtest (`dnp_oracle`), les joueurs sans minutes le
    soir D sont marqués « Out » : même chemin."""
    out_by_team: dict[str, set[int]] = defaultdict(set)
    for pid, row in players.items():
        if row.get("injury_status") in HARD_OUT_STATUSES and row.get("team"):
            out_by_team[row["team"]].add(pid)
    if not out_by_team:
        return {}
    logs_by_team: dict[str, list[GameLog]] = defaultdict(list)
    for log in logs:
        if log.team in out_by_team:
            logs_by_team[log.team].append(log)
    result = {}
    for team, out in out_by_team.items():
        shares = team_shares(logs_by_team[team], team, today)
        result[team] = sum(share for pid in out if (share := shares.get(pid, 0.0)) >= ABSENT_MIN_SHARE)
    return result


def expected_margins(*, today: date, players: dict[int, dict], games: list[dict], season_games: list[dict],
                     logs: list[GameLog], p: EloParams) -> dict[str, float]:
    """Écart attendu (domicile − extérieur) de chaque match de `games`, par
    id, avec les notes d'avant `today` (aucun résultat de `today` ni après).
    Correction blessures (`adjusted`) seulement pour les matchs de `today`
    (les statuts décrivent ce soir) et seulement si `p.elo_per_share` ≠ 0
    (sinon résultat identique, sans le coût de `team_shares`)."""
    ratings = ratings_before(season_games, today, p)
    absent = absent_shares(today=today, players=players, logs=logs) if p.elo_per_share else {}
    out: dict[str, float] = {}
    for g in games:
        if g.get("id") is None:
            continue   # sans id : aucun écart plutôt qu'un écart partagé sous la clé "None"
        home, away = g["home_team"], g["away_team"]
        r_home, r_away = ratings.get(home, START_RATING), ratings.get(away, START_RATING)
        if as_date(g["date"]) == today:
            r_home = adjusted(r_home, absent.get(home, 0.0), p)
            r_away = adjusted(r_away, absent.get(away, 0.0), p)
        out[str(g["id"])] = expected_margin(r_home, r_away, p)
    return out
