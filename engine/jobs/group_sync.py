"""Relevé nocturne de l'équipe TrashTalk #MNTBRLLS (spec course du groupe).

Lit la page équipe (onglets Général et du mois) et la fiche de chaque membre
dans le Chrome de l'utilisateur, via une session Claude sans fenêtre
(engine/group/capture.py), puis écrit membres, picks, relevés et x2 du mois
(migration 038).

  python -m engine.jobs.group_sync                 # relevé (00h10)
  python -m engine.jobs.group_sync --check         # relevé + contrôle du x2 (9h00)
  python -m engine.jobs.group_sync --declare-x2 2026-12 Tirouze=probable ...
"""
import argparse
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from engine.group.parse import (
    FichePick,
    MemberRow,
    SessionExpired,
    assert_team_page,
    parse_deck_numbers,
    parse_member_fiche,
    parse_team_general,
    parse_team_month,
)
from engine.group.capture import DumpPages, capture, check_login
from engine.group.race import check_x2, month_x2_status
from engine.io.espn import match_injury_to_player
from engine.rules.game_types import is_eligible, season_for_date

PARIS = ZoneInfo("Europe/Paris")
MEMBERS = {"LeMaritime", "Tirouze", "sowbiba", "Flavablazer", "fafane", "Obskurt"}
ME = "sowbiba"
MONTHS_FR = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août",
             "Septembre", "Octobre", "Novembre", "Décembre"]
SCORED_FROM_HOUR = 7  # avant 7h (Paris), un « 0 » de TrashTalk = pas encore noté


class TTPages(Protocol):
    def team(self, tab: str) -> tuple[str, dict[str, int]]: ...
    def fiche(self, tt_id: int) -> str: ...


@dataclass
class RunResult:
    picks: int = 0
    warnings: list[str] = field(default_factory=list)


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _game_for(games_by_date: dict[str, list[dict]], d: date, team: str | None) -> str | None:
    for g in games_by_date.get(d.isoformat(), []):
        if team in (g["home_team"], g["away_team"]):
            return g["id"]
    return None


def _game_from_logs(repo, rows: list[dict], today: date) -> None:
    """Match d'un pick d'après le box score du joueur ce soir-là, quand il
    existe : l'équipe actuelle du joueur est fausse après un transfert."""
    pids = {r["player_id"] for r in rows if r["player_id"] is not None}
    if not pids:
        return
    played = {(l["player_id"], str(l["date"])[:10]): l["game_id"]
              for l in repo.game_logs_between(today - timedelta(days=40), today, pids)}
    for r in rows:
        r["game_id"] = played.get((r["player_id"], r["date"]), r["game_id"])


def night_of(now_paris: datetime) -> date:
    """Soirée (date US) relevée : picks révélés à minuit Paris, notés le matin."""
    return (now_paris - timedelta(hours=12)).date()


def _pick_rows(member: MemberRow, fiche_text: str, players: list[dict],
               games_by_date: dict[str, list[dict]], now_paris: datetime, warnings: list[str]):
    """(lignes avec is_x2, lignes sans is_x2 connu) pour un membre."""
    picks = parse_member_fiche(fiche_text)
    if not picks or picks[0].player_name != member.last_pick_name:
        # Fiche vide ou en retard sur la page Général : le pick révélé vient de
        # la page Général, daté de la soirée relevée.
        warnings.append(f"{member.pseudo} : fiche sans le dernier pick ({member.last_pick_name}), "
                        "pris sur la page équipe")
        picks = [FichePick(night_of(now_paris), member.last_pick_name, None, None)] + picks
    with_x2, without_x2 = [], []
    for i, fp in enumerate(picks):
        latest = i == 0
        score, x2 = fp.score, fp.is_x2
        if latest:
            if score is None:
                score = member.last_pick_score
            if score == 0 and now_paris.hour < SCORED_FROM_HOUR:
                score = None  # « 0 » affiché avant que la soirée soit notée
            x2 = member.last_pick_x2 or bool(x2)
        pid = match_injury_to_player(fp.player_name, players)
        if pid is None:
            warnings.append(f"{member.pseudo} : joueur TrashTalk introuvable « {fp.player_name} » ({fp.date})")
        team = next((p["team"] for p in players if p["id"] == pid), None)
        row = {"tt_id": member.tt_id, "date": fp.date.isoformat(), "player_id": pid,
               "player_name_tt": fp.player_name, "game_id": _game_for(games_by_date, fp.date, team),
               "score": score, "updated_at": now_paris.astimezone(UTC).isoformat()}
        if x2 is None:
            without_x2.append(row)
        else:
            with_x2.append({**row, "is_x2": x2})
    return with_x2, without_x2


def run(repo, pages: TTPages, now: datetime, expected: set[str] = MEMBERS, check: bool = False) -> RunResult:
    res = RunResult()
    now_paris = now.astimezone(PARIS)
    text, links = pages.team("general")
    assert_team_page(text, expected)
    members = parse_team_general(text, links)
    if {m.pseudo for m in members} != expected:
        raise SessionExpired("classement incomplet sur la page équipe")
    try:
        month = parse_team_month(pages.team("month")[0])
    except Exception as exc:  # onglet du mois absent (1er du mois, page modifiée)
        month = {}
        res.warnings.append(f"onglet du mois illisible : {type(exc).__name__}")
    decks = _read_decks(pages, text, expected, res.warnings)
    fiches = {m.tt_id: pages.fiche(m.tt_id) for m in members}  # tout lire avant d'écrire

    players = repo.load_players()
    today = now_paris.date()
    games_by_date: dict[str, list[dict]] = {}
    for g in repo.load_games_between(today - timedelta(days=40), today):
        if is_eligible(g.get("game_type", "regular")):
            games_by_date.setdefault(str(g["date"])[:10], []).append(g)

    repo.upsert_group_members([{"tt_id": m.tt_id, "pseudo": m.pseudo, "is_me": m.pseudo == ME} for m in members])
    nights: set[date] = set()
    night = night_of(now_paris)
    rows_by_member = {m.tt_id: _pick_rows(m, fiches[m.tt_id], players, games_by_date, now_paris, res.warnings)
                      for m in members}
    _game_from_logs(repo, [r for pair in rows_by_member.values() for rows in pair for r in rows], today)
    for m in members:
        with_x2, without_x2 = rows_by_member[m.tt_id]
        for rows in (with_x2, without_x2):
            if rows:
                repo.upsert_group_picks(rows)
        res.picks += len(with_x2) + len(without_x2)
        nights |= {date.fromisoformat(r["date"]) for r in with_x2 + without_x2}

        played_last_night = any(r["date"] == night.isoformat() for r in with_x2 + without_x2)
        if check and played_last_night:
            prev = repo.last_group_snapshot(m.tt_id, before=now - timedelta(hours=12))
            fresh = prev and datetime.fromisoformat(str(prev["taken_at"])) > now - timedelta(hours=36)
            if fresh and m.last_pick_score and not check_x2(prev["season_total"], m.season_total,
                                                          m.last_pick_score, m.last_pick_x2):
                res.warnings.append(
                    f"{m.pseudo} : total {prev['season_total']} → {m.season_total} incohérent avec "
                    f"{m.last_pick_name} {m.last_pick_score}{' x2' if m.last_pick_x2 else ''}")

    month_total = {p: v for p, v in month.items()}
    repo.insert_group_snapshots([{
        "tt_id": m.tt_id, "taken_at": now.isoformat(), "season_total": m.season_total,
        "month_total": month_total.get(m.pseudo, (None, None))[0],
        "best_picks": month_total.get(m.pseudo, (None, None))[1],
        "national_rank": m.national_rank} for m in members])

    by_pseudo = {m.pseudo: m.tt_id for m in members}
    season = season_for_date(night)
    repo.upsert_group_deck_totals([
        {"tt_id": by_pseudo[p], "season": season, "deck_no": no, "total": total, "best_picks": bp,
         "updated_at": now.isoformat()}
        for no, rows in decks.items() for p, (total, bp) in rows.items()])

    # Mon x2 : la table picks de l'app connaît aussi ceux joués avant le relevé.
    my_x2 = [date.fromisoformat(str(p["date"])[:10]) for p in repo.load_picks(season) if p.get("is_x2")]
    my_x2 = [d for d in my_x2 if d <= night]  # un x2 prévu plus tard n'est pas joué
    for ms in sorted({_month_start(d) for d in nights}):
        res.warnings += _update_month_x2(repo, members, ms, my_x2)
    return res


def _read_decks(pages: TTPages, general_text: str, expected: set[str],
                warnings: list[str]) -> dict[int, dict[str, tuple[int, int]]]:
    """Classements des onglets Deck en cours et précédent, par numéro de deck.
    Facultatifs : un onglet absent ou douteux donne un avertissement."""
    numbers = parse_deck_numbers(general_text)
    out = {}
    for i, tab in enumerate(("deck_current", "deck_previous")):
        try:
            rows = parse_team_month(pages.team(tab)[0])
            if i >= len(numbers) or set(rows) != expected:
                raise ValueError("membres ou numéro de deck manquants")
            out[numbers[i]] = rows
        except Exception as exc:
            warnings.append(f"onglet {tab.replace('_', ' ')} illisible : {type(exc).__name__}")
    return out


def _month_end(ms: date) -> date:
    return (ms.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def _update_month_x2(repo, members: list[MemberRow], ms: date, my_x2: list[date] = ()) -> list[str]:
    current = repo.group_x2_month(ms)
    picks = repo.group_picks_between(ms, _month_end(ms))
    rows, warnings = [], []
    for m in members:
        prev = current.get(m.tt_id)
        declared = prev["status"] if prev and prev["source"] == "declared" else None
        dates = [date.fromisoformat(str(p["date"])[:10]) for p in picks if p["tt_id"] == m.tt_id and p.get("is_x2")]
        if m.pseudo == ME:
            dates = sorted(set(dates) | {d for d in my_x2 if _month_start(d) == ms})
        status, source, w = month_x2_status(declared, dates)
        warnings += [f"{m.pseudo} : {x}" for x in w]
        from_app = m.pseudo == ME and dates and set(dates) <= set(my_x2)  # le même x2, daté par l'app
        if declared in ("used", "probable") and source == "read" and not from_app:
            warnings.append(f"{m.pseudo} : x2 déclaré « {declared} » puis un x2 relevé : deuxième x2 du mois ?")
        rows.append({"tt_id": m.tt_id, "month": ms.isoformat(), "status": status, "source": source})
    repo.upsert_group_x2_month(rows)
    return warnings


def declare_x2(repo, month: date, statuses: dict[str, str]) -> None:
    """Déclaration manuelle du x2 d'un mois (pseudo → used/probable/unused)."""
    by_pseudo = {m["pseudo"]: m["tt_id"] for m in repo.load_group_members()}
    unknown = set(statuses) - set(by_pseudo)
    if unknown:
        raise ValueError(f"membres inconnus : {', '.join(sorted(unknown))} (lancer un relevé d'abord)")
    repo.upsert_group_x2_month([{"tt_id": by_pseudo[p], "month": _month_start(month).isoformat(),
                                 "status": s, "source": "declared"} for p, s in statuses.items()])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--declare-x2", nargs="+", metavar=("MOIS", "PSEUDO=STATUT"))
    args = ap.parse_args(argv)
    from engine.io.repo import SupabaseRepo
    repo = SupabaseRepo.from_env()
    if args.declare_x2:
        month = date.fromisoformat(args.declare_x2[0] + "-01")
        declare_x2(repo, month, dict(kv.split("=", 1) for kv in args.declare_x2[1:]))
        print(f"x2 de {month:%m/%Y} déclarés : {', '.join(args.declare_x2[1:])}")
        return 0

    now = datetime.now(UTC)
    log_id = repo.start_log("group_sync")
    try:
        dump = capture(MONTHS_FR[night_of(now.astimezone(PARIS)).month - 1])
        if dump["general"] is None:
            raise SessionExpired(dump.get("failure") or
                                 "page équipe absente de la capture (Chrome fermé, extension "
                                 "déconnectée ou TrashTalk déconnecté)")
        res = run(repo, DumpPages(dump), now, check=args.check)
        res.warnings = dump.get("warnings", []) + res.warnings
        login = check_login(now.astimezone(PARIS).date())
        if login:
            res.warnings.append(login)
            if args.check:  # une alerte bureau par jour, au relevé du matin
                try:
                    subprocess.run(["notify-send", "-u", "critical", "TTFL : connexion Claude", login],
                                   env={**os.environ, "DISPLAY": ":0"}, check=False, timeout=10,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    pass
    except SessionExpired as exc:
        repo.finish_log(log_id, status="error",
                        error=f"Relevé TrashTalk impossible : {exc}")
        print(f"group_sync : {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        repo.finish_log(log_id, status="error", error=str(exc))
        raise
    repo.finish_log(log_id, status="success", players_updated=res.picks,
                    error="; ".join(res.warnings) if res.warnings else None)
    print(f"group_sync {now.astimezone(PARIS):%d/%m %H:%M} : {res.picks} picks, {len(res.warnings)} avertissement(s)")
    for w in res.warnings:
        print(f"  ⚠ {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
