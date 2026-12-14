"""Lecture du texte des pages TrashTalk (page équipe, fiche d'un membre).

Fonctions pures sur le texte visible (`inner_text("main")`) : le relevé
(engine/jobs/group_sync.py) s'occupe du navigateur. Formats observés le
14/12/2026 : pick « Joueur (54 pts) » ou, en x2, « Joueur (0*2) » ;
total « 1 997 pts » (espaces fines ou insécables possibles).
"""
import re
from dataclasses import dataclass
from datetime import date, datetime

_SPACES = re.compile(r"[\s  ]")
_TOTAL = re.compile(r"^([\d\s  ]+) pts$")
_PICK = re.compile(r"^(.+) \((-?\d+)(?: pts|\*2)\)$")
_RANK = re.compile(r"^\d+$")
_BP = re.compile(r"^BP x(\d+)$")
_DATE = re.compile(r"^(\d{2})-(\d{2})-(\d{4})$")
_FICHE_SCORE = re.compile(r"^(-?\d+)(?:\s*[×*x]\s*2(?:\s*=\s*-?\d+)?)?(?: pts)?$")


class SessionExpired(Exception):
    """La page lue n'est pas la page équipe (page de connexion, erreur)."""


@dataclass(frozen=True)
class MemberRow:
    pseudo: str
    tt_id: int
    national_rank: int
    season_total: int
    last_pick_name: str
    last_pick_score: int
    last_pick_x2: bool


@dataclass(frozen=True)
class FichePick:
    date: date
    player_name: str
    score: int | None
    is_x2: bool | None


def _int(s: str) -> int:
    return int(_SPACES.sub("", s))


def _lines(text: str) -> list[str]:
    return [l.strip() for l in text.splitlines() if l.strip()]


def assert_team_page(text: str, expected: set[str]) -> None:
    present = set(_lines(text))
    missing = expected - present
    if missing:
        raise SessionExpired(f"page équipe illisible (membres absents : {', '.join(sorted(missing))})")


def parse_team_general(text: str, links: dict[str, int]) -> list[MemberRow]:
    """Blocs « rang / pseudo / total / pick » de l'onglet Général."""
    lines = _lines(text)
    rows = []
    for i in range(len(lines) - 3):
        rank, pseudo, total, pick = lines[i:i + 4]
        if pseudo not in links or not _RANK.match(rank):
            continue
        t, p = _TOTAL.match(total), _PICK.match(pick)
        if not t or not p:
            continue
        rows.append(MemberRow(pseudo=pseudo, tt_id=links[pseudo], national_rank=int(rank),
                              season_total=_int(t.group(1)), last_pick_name=p.group(1),
                              last_pick_score=int(p.group(2)), last_pick_x2=pick.endswith("*2)")))
    return rows


def parse_team_month(text: str) -> dict[str, tuple[int, int]]:
    """Onglet du mois : « rang / pseudo / total [/ BP xN] » → (total, Best Picks)."""
    lines = _lines(text)
    out: dict[str, tuple[int, int]] = {}
    for i in range(len(lines) - 2):
        rank, pseudo, total = lines[i:i + 3]
        t = _TOTAL.match(total)
        if not _RANK.match(rank) or not t or _RANK.match(pseudo):
            continue
        bp = _BP.match(lines[i + 3]) if i + 3 < len(lines) else None
        out[pseudo] = (_int(t.group(1)), int(bp.group(1)) if bp else 0)
    return out


def parse_member_fiche(text: str) -> list[FichePick]:
    """Tableau « 5 derniers picks » (Date / Joueur / TTFL), du plus récent au plus ancien."""
    lines = _lines(text)
    try:
        start = lines.index("TTFL") + 1
    except ValueError:
        return []
    picks: list[FichePick] = []
    i = start
    while i + 1 < len(lines):
        m = _DATE.match(lines[i])
        if not m:
            break
        d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date()
        name = lines[i + 1]
        score, x2, step = None, None, 2
        if i + 2 < len(lines) and not _DATE.match(lines[i + 2]):
            s = _FICHE_SCORE.match(lines[i + 2])
            if s:
                score, x2, step = int(s.group(1)), bool(re.search(r"[×*x]\s*2", lines[i + 2])), 3
        picks.append(FichePick(d, name, score, x2))
        i += step
    return sorted(picks, key=lambda p: p.date, reverse=True)
