"""Décision du soir et plan 30 jours (S1, S2, S3 : soirée x2 du mois).

Reco du soir (L1) = best-available trié par valeur S1. Le plan est indicatif
jusqu'à sa validation par backtest (L2, règle d'activation de la spec §7,
voir engine.strategy.config.TONIGHT_SOURCE).
Les règles de disponibilité viennent de engine.rules : en PO, le même
calcul applique automatiquement le pick-and-drop et les éliminations (la
stratégie PO dédiée arrive en L3).
"""
import logging
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from engine.rules.availability import COOLDOWN_DAYS, PickRow, SecondChance, SeriesRow, is_available
from engine.rules.calendar import Night
from engine.rules.game_types import is_eligible
from engine.stats.availability_prob import (HARD_OUT_STATUSES, REST_STATUS, future_p_play, is_rest,
                                           parse_return_date, tonight_p_play)
from engine.stats.blowout import BlowoutModel
from engine.stats.profile import PlayerProfile
from engine.stats.projection import GameContext, project, rest_days
from engine.stats.team_defense import opp_factor
from engine.strategy.config import TONIGHT_SOURCE
from engine.strategy.planner import Cell, PlanEntry, solve
from engine.strategy.value import X2_MONTHS, future_value, lock_value, tonight_value, x2_gain

log = logging.getLogger(__name__)

HORIZON_DAYS = 30
MIN_EXP_MINUTES = 15.0
# Quarantaine de retour levée dès que le joueur a joué le dernier match de son
# équipe avec des minutes normales (≥ 75 % de ses minutes attendues). Étude
# du 24/11/2026 (2025-26 + 2026-27, joueurs ≥ 28 TTFL) : un joueur revenu
# joue ensuite 79-81 % du temps (85 % pour la référence) et marque 99 % de sa
# moyenne ; un joueur absent au dernier match ne joue que 36-52 % du temps.
RETURN_MIN_MINUTES_SHARE = 0.75
TOP_RECOMMENDATIONS = 50
# Une réservation future reste contestable : le plan ne propose un autre
# joueur que s'il rapporte au moins cette marge (points attendus, décote du
# futur comprise) sur l'ensemble du plan — sinon il changerait d'avis chaque
# jour pour des écarts qui ne sont que du bruit.
CHALLENGE_MARGIN = 3.0
# Coéquipier majeur absent : sans le n°1 de l'équipe, les autres joueurs de
# rotation marquent plus (+2,2 points pour les n°2 et n°3, +1,8 pour les
# autres, ≈ +7 % ; data/box-scores/analyse_facteurs.py). Validé hors
# échantillon sur 5 saisons (validation_hors_echantillon.py) : +1,7 ± 0,3
# observé sur 8 410 cas, +2,3 quand l'absence n'est pas encore dans le profil.
# L'effet inverse (n°2 absent → n°1) ne se vérifie pas hors échantillon
# (0,0 ± 0,8 sur 1 262 cas) : pas de bonus dans ce sens.
TEAMMATE_OUT_TOP1 = 0.07
# Absence assez certaine pour en tirer un bonus : « Probable » ou
# « Day-To-Day » écartent le joueur lui-même (aucun risque) mais ne
# justifient pas de parier sur son absence.
SURE_OUT_STATUSES = frozenset({"Out", "Out For Season", "Suspended"})


@dataclass
class DecisionInputs:
    today: date
    nights: list[Night]
    games: list[dict]
    players: dict[int, dict]
    profiles: dict[int, PlayerProfile]
    recent_logs: dict[int, list[dict]]
    defense: dict[str, dict[str, float]]
    picks: list[PickRow]
    second_chances: list[SecondChance] = field(default_factory=list)
    series: list[SeriesRow] = field(default_factory=list)
    x2_used_months: frozenset[tuple[int, int]] = frozenset()   # mois où un pick is_x2 existe déjà
    # Joueurs déjà doublés cette saison : règle TTFL 2026-27, « tu ne peux pas
    # poser le x2 plusieurs fois sur le même joueur ».
    x2_used_players: frozenset[int] = frozenset()
    # Facteur « écart de force » (L3a §2), rempli par build_decision_inputs
    # seulement si activé : écart attendu (domicile − extérieur) par id de
    # match, et modèle calibré à passer explicitement à decide(blowout=...).
    expected_margins: dict[str, float] = field(default_factory=dict)
    blowout_model: BlowoutModel | None = None
    # Bonus « coéquipier majeur absent » (inputs.teammate_context).
    team_leaders: dict[str, list[int]] = field(default_factory=dict)
    played_with: dict[tuple[int, int], float] = field(default_factory=dict)


@dataclass(frozen=True)
class Recommendation:
    cell: Cell
    lock_value: float
    locked_until: date
    best_future: Cell | None
    is_pick: bool = False   # joueur déjà pické ce soir (affiché à son rang, badge « ton pick »)
    reserved_on: date | None = None   # joueur réservé sur cette soirée future (contestable)


@dataclass(frozen=True)
class Reservation:
    """Réservation future contestable : le joueur de l'utilisateur et sa
    cellule ce soir-là (None s'il n'a pas de profil ou pas de match éligible).
    `cell.p_play` vaut 0 s'il est absent certain."""
    player_id: int
    cell: Cell | None


@dataclass
class Decision:
    tonight: date | None
    recommendations: list[Recommendation]
    plan: dict[date, PlanEntry]
    reservations: dict[date, Reservation] = field(default_factory=dict)


def _game_date(g: dict) -> date:
    d = g["date"]
    return d if isinstance(d, date) else date.fromisoformat(str(d)[:10])


def _is_phantom(game: dict, completed_pairs: set[tuple[str, frozenset[str]]]) -> bool:
    """R13 (jobs) : un match de PO programmé dont la série est déjà terminée
    la même saison n'a jamais lieu. Sans clé "status" (matchs historiques /
    régulière), ou sans "season", jamais considéré fantôme."""
    if game.get("game_type") != "playoffs" or game.get("status") != "scheduled":
        return False
    season = game.get("season")
    if season is None:
        return False
    pair = frozenset({game["home_team"], game["away_team"]})
    return (season, pair) in completed_pairs


def _x2_months(inputs: DecisionInputs, horizon: dict[date, Night]) -> dict[tuple[int, int], bool]:
    """S3/R10 : mois (année, mois) de l'horizon où un x2 est encore
    disponible (novembre–avril, saison régulière, pas déjà utilisé) → forcé
    si la dernière soirée SR éligible du mois dans `inputs.nights` tombe dans
    l'horizon. Suppose que `inputs.nights` couvre au-delà de l'horizon
    (daily_sync charge 35 j) : sinon un mois serait forcé à tort."""
    if not horizon:
        return {}
    last_in_horizon = max(horizon)
    last_of_month: dict[tuple[int, int], date] = {}
    for n in inputs.nights:
        if n.is_phantom or n.n_eligible_games <= 0 or n.mode != "regular":
            continue
        key = (n.date.year, n.date.month)
        last_of_month[key] = max(last_of_month.get(key, n.date), n.date)
    months = {(d.year, d.month) for d, n in horizon.items() if n.mode == "regular"}
    return {m: last_of_month[m] <= last_in_horizon for m in sorted(months)
            if m[1] in X2_MONTHS and m not in inputs.x2_used_months}


def _picked_cells(inputs: DecisionInputs, nights: dict[date, Night],
                  x2_months: dict[tuple[int, int], bool], games_by_night: dict[date, list[dict]],
                  estimate, decay: float | None) -> dict[date, Cell]:
    """Cellule planificateur du joueur pické, pour chaque soirée déjà pickée
    de l'horizon en saison régulière dans un mois où le x2 est encore
    disponible (`x2_months`). Calculée comme les autres cellules (projection,
    p_play, valeur, gain x2) mais sans le filtre de disponibilité : le
    cooldown de son propre pick l'exclurait. Soirée ignorée si le joueur n'a
    pas de profil ou pas de match éligible ce soir-là."""
    latest: dict[date, PickRow] = {}
    for p in inputs.picks:
        if p.date not in latest or p.id > latest[p.date].id:
            latest[p.date] = p
    out: dict[date, Cell] = {}
    for d, pick in latest.items():
        night = nights.get(d)
        if night is None or night.mode != "regular" or (d.year, d.month) not in x2_months:
            continue
        row = inputs.players.get(pick.player_id)
        if row is None or inputs.profiles.get(pick.player_id) is None:
            continue
        team = row["team"]
        game = next((g for g in games_by_night[d] if team in (g["home_team"], g["away_team"])), None)
        if game is None:
            continue
        is_home = game["home_team"] == team
        opponent = game["away_team"] if is_home else game["home_team"]
        k = (d - inputs.today).days
        projection, p, ctx = estimate(pick.player_id, team, opponent, is_home, d, k, game)
        out[d] = Cell(pick.player_id, d, projection, p, future_value(k, p, projection, decay), ctx,
                      x2_gain=x2_gain(p, projection, inputs.profiles[pick.player_id].stddev))
    return out


def decide(inputs: DecisionInputs, tonight_source: str = TONIGHT_SOURCE, decay: float | None = None,
           blowout: BlowoutModel | None = None) -> Decision:
    """`blowout` : modèle du facteur « écart de force » (L3a §2), en
    général `inputs.blowout_model`. None (défaut) → projections exactement
    celles d'avant L3a (contexte sans écart attendu, aucun facteur)."""
    today = inputs.today
    nights = {n.date: n for n in inputs.nights
              if not n.is_phantom and n.n_eligible_games > 0 and 0 <= (n.date - today).days < HORIZON_DAYS}

    # Réservations futures contestables : elles ne bloquent ni le joueur ce
    # soir ni leur soirée dans le plan. Restent figées : le pick du soir, les
    # picks passés (cooldown R3) et une réservation x2 (le x2 du mois y est
    # engagé). Tout le reste de la fonction travaille sur `inputs.picks`
    # sans les réservations contestables.
    soft: dict[date, PickRow] = {}
    for p in inputs.picks:
        if p.date > today and p.date in nights and nights[p.date].mode == "regular" and not p.is_x2:
            if p.date not in soft or p.id > soft[p.date].id:
                soft[p.date] = p
    soft_ids = {p.id for p in inputs.picks
                if p.date in soft and not p.is_x2}   # doublons d'une même soirée compris
    reserved_on: dict[int, date] = {}
    for d in sorted(soft):
        reserved_on.setdefault(soft[d].player_id, d)
    inputs = replace(inputs, picks=[p for p in inputs.picks if p.id not in soft_ids])

    completed_pairs = {(s.season, frozenset({s.home_team, s.away_team}))
                        for s in inputs.series if s.status == "completed"}

    team_dates: dict[str, list[date]] = defaultdict(list)
    games_by_night: dict[date, list[dict]] = defaultdict(list)
    for g in inputs.games:
        if _is_phantom(g, completed_pairs):
            continue
        d = _game_date(g)
        team_dates[g["home_team"]].append(d)
        team_dates[g["away_team"]].append(d)
        if d in nights and is_eligible(g.get("game_type", "unknown")):
            games_by_night[d].append(g)
    for dates in team_dates.values():
        dates.sort()

    roster: dict[str, list[int]] = defaultdict(list)
    for pid, row in inputs.players.items():
        if row.get("active", True):
            roster[row["team"]].append(pid)

    def _sure_out(pid: int, d: date, k: int) -> bool:
        """Le joueur est-il absent de `d` avec assez de certitude ?"""
        row = inputs.players.get(pid) or {}
        status = row.get("injury_status")
        if status not in SURE_OUT_STATUSES:
            return False
        if k == 0 or status == "Out For Season":
            return True
        back = parse_return_date(row.get("injury_return_date"))
        return back is not None and d < back

    def _teammate_boost(pid: int, team: str, d: date, k: int) -> tuple[float, str | None]:
        leaders = inputs.team_leaders.get(team, [])
        if not leaders or inputs.players.get(pid, {}).get("team") != team:
            return 1.0, None
        if pid == leaders[0]:
            return 1.0, None
        lid, gain = leaders[0], TEAMMATE_OUT_TOP1
        share = inputs.played_with.get((pid, lid), 0.0)
        if share <= 0 or not _sure_out(lid, d, k):
            return 1.0, None
        return 1.0 + gain * share, inputs.players[lid].get("name")

    def _returned(pid: int, team: str, exp_minutes: float, last_seen: date | None) -> bool:
        """Le joueur a joué le dernier match passé de son équipe, après son
        dernier signalement, avec des minutes normales. Box score manquant →
        considéré absent (prudence)."""
        last_team = max((x for x in team_dates.get(team, []) if x < today), default=None)
        logs = inputs.recent_logs.get(pid, [])
        if last_team is None or last_seen is None or not logs or logs[0].get("date") is None:
            return False
        played_on = logs[0]["date"]
        if isinstance(played_on, str):
            played_on = date.fromisoformat(played_on[:10])
        # Tolérance d'un jour : un match daté D (heure US) finit le matin de
        # D+1 à Paris, et ESPN affiche souvent encore le joueur à la synchro
        # de ce matin-là (cas Zion, joué 40 min le 23/11, vu signalé le 24/11).
        return (played_on >= last_team and played_on >= last_seen - timedelta(days=1)
                and (logs[0].get("minutes") or 0) >= RETURN_MIN_MINUTES_SHARE * exp_minutes)

    def _estimate(pid: int, team: str, opponent: str, is_home: bool, d: date, k: int, game: dict
                  ) -> tuple[float, float, GameContext]:
        """(projection, p_play, contexte) d'un joueur sur un match (S1)."""
        profile = inputs.profiles[pid]
        row = inputs.players[pid]
        status = row.get("injury_status")
        rd = rest_days(team, d, team_dates)
        margin = None
        if blowout is not None and game.get("id") is not None:
            home_margin = inputs.expected_margins.get(str(game["id"]))
            if home_margin is not None:
                margin = home_margin if is_home else -home_margin
        mate_factor, mate_name = _teammate_boost(pid, team, d, k)
        ctx = GameContext(opponent, is_home, rd, opp_factor(inputs.defense, opponent, row.get("position", "F")),
                          expected_margin=margin, teammate_factor=mate_factor, teammate_out=mate_name)
        projection = project(profile, ctx, blowout)
        # Statut levé par ESPN : la période de sécurité court depuis le
        # dernier jour où il était signalé (`injury_last_seen`).
        return_date = parse_return_date(row.get("injury_return_date") if status
                                        else row.get("injury_last_seen"))
        # Repos : écarté le soir même s'il est signalé, aucune période de
        # sécurité (ni avant ni après la levée du statut).
        if (is_rest(row.get("injury_detail"), row.get("injury_short_comment")) if status
                else row.get("injury_last_status") == REST_STATUS):
            return_date = None
            if k > 0:
                status = None
        # Statut levé et joueur revenu : plus de quarantaine (seul le
        # taux de présence et le motif DNP récent jouent).
        if not status and _returned(pid, team, profile.exp_minutes,
                                    parse_return_date(row.get("injury_last_seen"))):
            return_date = None
        b2b = rd == 0
        if k == 0:
            p = tonight_p_play(injury_status=status, recent_logs=inputs.recent_logs.get(pid, []),
                               is_b2b_second=b2b, exp_minutes=profile.exp_minutes,
                               night=d, return_date=return_date, base=profile.base)
        else:
            p = future_p_play(injury_status=status, availability_rate=profile.availability_rate,
                              is_b2b_second=b2b, exp_minutes=profile.exp_minutes,
                              night=d, return_date=return_date, days_ahead=k, base=profile.base)
        return projection, p, ctx

    # Pick du soir : son propre pick le bloquerait (cooldown), il disparaîtrait
    # des recos. On le note comme s'il n'était pas pické (case du soir + coût
    # de blocage via ses soirées futures « fantômes », hors planificateur).
    tonight_pick = max((p for p in inputs.picks if p.date == today), key=lambda p: p.id, default=None)
    shadow: list[tuple[int, int, date, float, float, GameContext]] = []

    raw = []  # (days_ahead, player_id, night, projection, p, ctx)
    for d, night in nights.items():
        k = (d - today).days
        for g in games_by_night[d]:
            for team, opponent, is_home in ((g["home_team"], g["away_team"], True),
                                            (g["away_team"], g["home_team"], False)):
                for pid in roster.get(team, []):
                    profile = inputs.profiles.get(pid)
                    if profile is None or profile.exp_minutes < MIN_EXP_MINUTES:
                        continue
                    row = inputs.players[pid]
                    status = row.get("injury_status")
                    if k == 0 and status in HARD_OUT_STATUSES:
                        continue
                    def _ok(exclude=None):
                        return is_available(player_id=pid, player_team=team, night=d, season=night.season,
                                            mode=night.mode, picks=inputs.picks,
                                            second_chances=inputs.second_chances, series=inputs.series,
                                            exclude_pick_id=exclude).ok
                    is_tonight_pick = tonight_pick is not None and pid == tonight_pick.player_id
                    ok = _ok()
                    as_shadow = False
                    if not ok and is_tonight_pick and _ok(tonight_pick.id):
                        if k == 0:
                            ok = True
                        else:
                            ok = as_shadow = True
                    if not ok:
                        continue
                    projection, p, ctx = _estimate(pid, team, opponent, is_home, d, k, g)
                    if p <= 0:      # absent certain (Out jusqu'à sa date de retour…) : aucune case
                        continue
                    (shadow if as_shadow else raw).append((k, pid, d, projection, p, ctx))

    # Dédoublonnage par (joueur, soirée) : une ligne de match dupliquée ne
    # doit produire qu'une seule cellule, celle de plus forte espérance
    # (p × projection, proportionnelle à la valeur qui en découlera).
    deduped: dict[tuple[int, date], tuple[int, int, date, float, float, GameContext]] = {}
    for entry in raw:
        _k, pid, d, projection, p, _ctx = entry
        key = (pid, d)
        existing = deduped.get(key)
        if existing is None or p * projection > existing[4] * existing[3]:
            deduped[key] = entry
    raw = list(deduped.values())

    future_ev: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for k, pid, _d, projection, p, _ctx in raw + shadow:
        if k > 0:
            future_ev[pid].append((k, p * projection))

    # Les cellules "recommandations" portent le coût du blocage de 30 j
    # (tonight_value) ; celles données au planificateur ne doivent pas le
    # compter une seconde fois, car l'affectation elle-même immobilise déjà
    # le joueur (une soirée = un joueur au plus une fois, R3).
    cells: list[Cell] = []
    planner_cells: list[Cell] = []
    for k, pid, d, projection, p, ctx in raw:
        if k == 0:
            reco_value = tonight_value(p, projection, lock_value(future_ev[pid], decay))
            plan_value = future_value(0, p, projection, decay)
        else:
            reco_value = plan_value = future_value(k, p, projection, decay)
        cell = Cell(pid, d, projection, p, reco_value, ctx)
        cells.append(cell)
        gain = x2_gain(p, projection, inputs.profiles[pid].stddev) if nights[d].mode == "regular" else 0.0
        kept = d in soft and soft[d].player_id == pid   # inertie : retirée du plan après résolution
        planner_cells.append(replace(cell, value=plan_value + (CHALLENGE_MARGIN if kept else 0.0), x2_gain=gain))

    x2_months = _x2_months(inputs, nights)
    fixed = {p.date for p in inputs.picks}
    free_nights = {d for d in nights if d not in fixed}
    # Soirées déjà pickées (réservations, pick du soir) dans un mois x2
    # ouvert : gardées dans le modèle avec une seule cellule, le joueur de
    # l'utilisateur, assignée d'office — le x2 peut ainsi se poser sur son
    # pick, et un mois forcé garde sa variable sur sa dernière soirée (I-2).
    forced_cells = _picked_cells(inputs, nights, x2_months, games_by_night, _estimate, decay)
    plan_nights = sorted(free_nights | set(forced_cells))
    required = set(forced_cells) | ({today} if today in free_nights else set())
    try:
        plan = solve([c for c in planner_cells if c.night in free_nights] + list(forced_cells.values()),
                     plan_nights, required=required, x2_months=x2_months,
                     x2_nights={d for d in plan_nights if nights[d].mode == "regular"},
                     x2_excluded=inputs.x2_used_players)
    except RuntimeError:
        # Le plan est indicatif : son échec ne doit jamais priver la soirée
        # de ses recommandations (écrites par daily_sync juste après).
        log.exception("planificateur en échec : plan vide, recommandations conservées")
        plan = {}
    for d, entry in plan.items():
        if d in soft and soft[d].player_id == entry.cell.player_id:
            plan[d] = PlanEntry(replace(entry.cell, value=entry.cell.value - CHALLENGE_MARGIN), entry.is_x2)

    reservations: dict[date, Reservation] = {}
    for d, pick in soft.items():
        row = inputs.players.get(pick.player_id)
        game = None if row is None else next(
            (g for g in games_by_night[d] if row["team"] in (g["home_team"], g["away_team"])), None)
        if row is None or game is None or inputs.profiles.get(pick.player_id) is None:
            reservations[d] = Reservation(pick.player_id, None)
            continue
        is_home = game["home_team"] == row["team"]
        k = (d - today).days
        projection, p, ctx = _estimate(pick.player_id, row["team"],
                                       game["away_team"] if is_home else game["home_team"], is_home, d, k, game)
        reservations[d] = Reservation(pick.player_id, Cell(pick.player_id, d, projection, p,
                                                           future_value(k, p, projection, decay), ctx))

    tonight = today if today in nights else None
    recommendations: list[Recommendation] = []
    if tonight is not None:
        future_cells: dict[int, list[Cell]] = defaultdict(list)
        for c in cells:
            if c.night != today:
                future_cells[c.player_id].append(c)
        for k, pid, d, projection, p, ctx in shadow:
            future_cells[pid].append(Cell(pid, d, projection, p, future_value(k, p, projection, decay), ctx))
        pick_pid = tonight_pick.player_id if tonight_pick is not None else None
        tonight_cells = sorted((c for c in cells if c.night == today), key=lambda c: c.value, reverse=True)
        shown = tonight_cells[:TOP_RECOMMENDATIONS]
        # Le pick du soir est toujours montré, même hors du top.
        shown += [c for c in tonight_cells[TOP_RECOMMENDATIONS:] if c.player_id == pick_pid]
        for c in shown:
            best = max(future_cells[c.player_id], key=lambda f: f.value, default=None)
            recommendations.append(Recommendation(
                cell=c, lock_value=lock_value(future_ev[c.player_id], decay),
                locked_until=today + timedelta(days=COOLDOWN_DAYS), best_future=best,
                is_pick=c.player_id == pick_pid, reserved_on=reserved_on.get(c.player_id)))

        if tonight_source == "plan":
            plan_entry = plan.get(today)
            if plan_entry is not None:
                plan_pid = plan_entry.cell.player_id
                idx = next((i for i, r in enumerate(recommendations) if r.cell.player_id == plan_pid), None)
                if idx is not None:
                    recommendations.insert(0, recommendations.pop(idx))
                else:
                    # Filtré hors du top (TOP_RECOMMENDATIONS) : reconstruire sa
                    # recommandation (même cellule S1 que les autres recos).
                    reco_cell = next((c for c in tonight_cells if c.player_id == plan_pid), None)
                    if reco_cell is not None:
                        best = max(future_cells[plan_pid], key=lambda f: f.value, default=None)
                        recommendations.insert(0, Recommendation(
                            cell=reco_cell, lock_value=lock_value(future_ev[plan_pid], decay),
                            locked_until=today + timedelta(days=COOLDOWN_DAYS), best_future=best,
                            reserved_on=reserved_on.get(plan_pid)))
                        del recommendations[TOP_RECOMMENDATIONS:]
    return Decision(tonight, recommendations, plan, reservations)


# Changer le pick du soir n'est proposé que si le deck entier y gagne plus que
# cette marge (miroir de TONIGHT_MARGIN côté web). Seuls les SWAP_CANDIDATES
# premiers recos qui dépassent le pick de plus de la marge ce soir sont
# simulés : chaque candidat coûte un decide() complet.
SWAP_CANDIDATES = 3


def _deck_points(decision: Decision, tonight_pid: int) -> float:
    """Points attendus (p × projection, x2 compris) du deck : le pick du soir
    plus le plan des soirées suivantes."""
    tonight = next((r.cell.p_play * r.cell.projection for r in decision.recommendations
                    if r.cell.player_id == tonight_pid), 0.0)
    return tonight + sum(e.cell.p_play * e.cell.projection * (2 if e.is_x2 else 1)
                         for d, e in decision.plan.items() if d != decision.tonight)


def swap_net_gains(inputs: DecisionInputs, decision: Decision, decay: float | None = None,
                   blowout: BlowoutModel | None = None) -> dict[int, float]:
    """Gain net, sur tout le deck, à remplacer le pick du soir par chacun des
    recos qui le dépassent ce soir de plus de CHALLENGE_MARGIN.

    `decision` = decide(inputs). Pour chaque candidat, decide() est relancé
    avec le candidat comme pick du soir : il quitte alors sa réservation
    future éventuelle (cooldown) et l'ancien pick redevient disponible. Le
    gain net est la différence de points attendus (ce soir + plan). Cas du
    25/11/2026 : SGA +7,7 ce soir, mais −14,6 le 02/12 où il était réservé.
    Vide sans pick du soir."""
    today = inputs.today
    tonight_picks = [p for p in inputs.picks if p.date == today]
    if decision.tonight != today or not tonight_picks:
        return {}
    pick = max(tonight_picks, key=lambda p: p.id)
    ev = {r.cell.player_id: r.cell.p_play * r.cell.projection for r in decision.recommendations}
    pick_ev = ev.get(pick.player_id, 0.0)
    candidates = [pid for pid, v in ev.items()
                  if pid != pick.player_id and v - pick_ev > CHALLENGE_MARGIN][:SWAP_CANDIDATES]
    if not candidates:
        return {}
    others = [p for p in inputs.picks if p.date != today]
    base = _deck_points(decision, pick.player_id)
    gains: dict[int, float] = {}
    for pid in candidates:
        alt_inputs = replace(inputs, picks=others + [replace(pick, player_id=pid)])
        alt = decide(alt_inputs, decay=decay, blowout=blowout)
        gains[pid] = _deck_points(alt, pid) - base
    return gains


def rank_tonight(recommendations: list[Recommendation], pick_pid: int | None,
                 gains: dict[int, float]) -> list[Recommendation]:
    """Ordre affiché des recos du soir quand un pick est déjà posé : d'abord
    les joueurs dont le gain net sur le deck (swap_net_gains) dépasse
    CHALLENGE_MARGIN, du meilleur gain au moins bon, puis le pick, puis les
    autres dans l'ordre du moteur. Même règle que l'alerte deck_change du web :
    le n°1 est le joueur à prendre. Inchangé sans pick ou si le pick n'est
    pas dans les recos (écarté, blessé)."""
    pick = next((r for r in recommendations if r.cell.player_id == pick_pid), None)
    if pick is None:
        return list(recommendations)
    better = sorted((r for r in recommendations
                     if r is not pick and gains.get(r.cell.player_id, float("-inf")) > CHALLENGE_MARGIN),
                    key=lambda r: -gains[r.cell.player_id])
    rest = [r for r in recommendations if r is not pick and r not in better]
    return better + [pick] + rest
