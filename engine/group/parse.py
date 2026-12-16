"""Lecture du texte des pages TrashTalk (page équipe, fiche d'un membre).

Fonctions pures sur le texte visible (`inner_text("main")`) : le relevé
(engine/jobs/group_sync.py) s'occupe du navigateur. Formats observés le
14/12/2026 : pick « Joueur (54 pts) » ou, en x2, « Joueur (0*2) » — devenu
« Joueur (24*2=48 pts) » le 16/12 (score brut d'abord, dans les deux cas) ;
total « 1 997 pts » (espaces fines ou insécables possibles).
"""
import re
from dataclasses import dataclass
from datetime import date, datetime

_SPACES = re.compile(r"[\s  ]")
_TOTAL = re.compile(r"^([\d\s  ]+) pts$")
_PICK = re.compile(r"^(.+) \((-?\d+)(?: pts|(\*2)(?:=-?\d+ pts)?)\)$")
_RANK = re.compile(r"^\d+$")
_BP = re.compile(r"^BP x(\d+)$")
_DATE = re.compile(r"^(\d{2})-(\d{2})-(\d{4})$")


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
                              last_pick_score=int(p.group(2)), last_pick_x2=bool(p.group(3))))
    return rows


def parse_team_month(text: str) -> dict[str, tuple[int, int]]:
    """Onglet du mois ou d'un deck (même format) : « rang / pseudo / total [/ BP xN] »
    → (total, Best Picks)."""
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


_DECK_TAB = re.compile(r"^Deck (\d+)$")


def parse_deck_numbers(text: str) -> list[int]:
    """Numéros des onglets « Deck N » de la page équipe, dans l'ordre affiché
    (deck en cours puis précédent, relevé le 14/12/2026)."""
    return [int(m.group(1)) for l in _lines(text) if (m := _DECK_TAB.match(l))]


_ROW = re.compile(r"^(\d{2})-(\d{2})-(\d{4})\s+(.+)$")
_SCORE_TOKEN = re.compile(r"^-?\d+$")


def parse_member_fiche(text: str) -> list[FichePick]:
    """Tableau « 5 derniers picks » de la fiche d'un membre, du plus récent au
    plus ancien. Format réel (14/12/2026) : une ligne par pick,
    « 13-12-2026 Darius Acuff Jr. 54 », colonne x2 vide sinon marquée après
    le score. Score absent tant que la soirée n'est pas notée (score None)."""
    picks: list[FichePick] = []
    lines = _lines(text)
    start = next((i + 1 for i, l in enumerate(lines) if l.startswith("Date Joueur")), None)
    if start is None:
        return []  # tableau absent ou replié : pas de lignes « meilleur/pire pick » par erreur
    for line in lines[start:]:
        m = _ROW.match(line)
        if not m:
            continue
        d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))).date()
        tokens = m.group(4).split()
        score, x2 = None, None
        if len(tokens) >= 3 and _SCORE_TOKEN.match(tokens[-2]):
            # « … 48 x2 » / « … 48 2 » / « … 48 ✓ » : score puis marque x2.
            score, x2, tokens = int(tokens[-2]), True, tokens[:-2]
        elif len(tokens) >= 2 and _SCORE_TOKEN.match(tokens[-1]):
            score, x2, tokens = int(tokens[-1]), False, tokens[:-1]
        picks.append(FichePick(d, " ".join(tokens), score, x2))
    return sorted(picks, key=lambda p: p.date, reverse=True)
