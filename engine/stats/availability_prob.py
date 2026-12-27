"""P(joue) : statut ESPN, date de retour, motif DNP récent, repos de back-to-back.

La fuite n°1 de 2025-26 (audit §9) : 17 zéros sur 162 picks. Un zéro coûte
la soirée ET bloque le joueur (R7), d'où une P(joue) aussi honnête que possible.
"""
from datetime import date, timedelta

# Probabilité de jouer selon le statut ESPN (observation empirique TTFL).
INJURY_PLAY_PROBABILITY = {
    "Out": 0.00,
    "Out For Season": 0.00,
    "Suspended": 0.00,
    "Doubtful": 0.20,
    "Questionable": 0.55,
    "Day-To-Day": 0.65,
    "Game-Time Decision": 0.55,
    "Probable": 0.85,
}

# Statuts qui retirent le joueur des candidats du soir.
HARD_OUT_STATUSES = frozenset({"Out", "Doubtful", "Out For Season", "Suspended"})

# Blessés signalés (correctif 2026-11, cas Edwards : Out jusqu'au 21/12 mais
# planifié à 100 % car seul le taux de présence comptait — les matchs manqués
# ne laissent pas de log). Choix utilisateur « aucun risque » : tout joueur
# au statut signalé est écarté des soirées futures jusqu'à INJURY_SAFETY_DAYS
# jours après sa date de retour ESPN ; sans date, sur les INJURY_SAFETY_DAYS
# premiers jours. Depuis le 24/11/2026, cette période après le retour est
# levée dès que le joueur a rejoué avec des minutes normales
# (regular.RETURN_MIN_MINUTES_SHARE).
INJURY_SAFETY_DAYS = 7

# 2e soir d'un back-to-back : le risque est la mise au repos, pas le score
# (ceux qui jouent marquent autant, voir projection.B2B_FACTOR).
# Mesure sur 5 saisons, 84 000 cas (data/box-scores/analyse_repos_b2b.py) —
# part des joueurs ayant joué la veille qui rejouent, rapportée à la même
# part avec repos : 40+ TTFL de moyenne 0,88 ; 35+ 0,92 ; titulaires 30+ min
# 0,94 ; les autres 0,957. Plus le joueur pèse, plus il est ménagé.
# Les paliers retenus sont volontairement PRUDENTS pour les titulaires
# (0,89 au lieu des 0,92-0,94 mesurés) : c'est la décote totale qu'appliquait
# le moteur avant (0,96 sur le score × 0,93 sur la présence), que le backtest
# ne permet pas d'alléger (changement mesuré seul : −0,7 et −1,4 point de
# moyenne sur 64 soirées, dans le bruit) et un zéro coûte la soirée ET bloque
# le joueur 30 jours (choix utilisateur du 14/11/2026 : prudence sur le repos).
B2B_REST_STAR_40 = 0.88
B2B_REST_STARTER = 0.89
B2B_REST_OTHERS = 0.955
B2B_REST_MIN_MINUTES = 30.0
B2B_REST_FACTOR = B2B_REST_STARTER   # nom historique


# Repos (« Rest », cas Tatum 22/11/2026) : ESPN le liste comme un blessé
# (Day-To-Day ou Out, détail « Rest (Other) »), mais ce n'est pas une
# blessure. Le joueur reste écarté le soir où il est signalé ; aucune
# période de sécurité ensuite. `daily_sync` note REST_STATUS dans
# `injury_last_status` pour s'en souvenir quand ESPN le retire de sa liste.
REST_STATUS = "Rest"


def is_rest(detail: str | None, short_comment: str | None) -> bool:
    """Signalement ESPN pour repos : détail « Rest … » ou « (rest) » dans le
    commentaire."""
    d = (detail or "").strip().lower()
    if d == "rest" or d.startswith("rest "):
        return True
    return "(rest)" in (short_comment or "").lower()


def play_probability(status: str | None) -> float:
    if not status:
        return 1.0
    return INJURY_PLAY_PROBABILITY.get(status, 1.0)


# Joueur revenu : dernier match joué avec des minutes normales (cette part des
# minutes attendues, la même que regular.RETURN_MIN_MINUTES_SHARE) après une
# ou deux absences sur les 3 derniers matchs. Mesure sur 4 saisons
# (2022-23 à 2025-26, joueurs à 20+ TTFL de moyenne, hors back-to-back) :
# il rejoue le match suivant 0,94 à 0,97 fois aussi souvent qu'un joueur
# sans absence (0,975 à 0,99 pour les 30+), que l'absence soit simple ou
# double. Avant le 28/12/2026 : 0,90 (une absence) et 0,55 (deux), ce qui
# écartait à tort une star tout juste revenue.
RETURNED_MINUTES_SHARE = 0.75
RETURNED_FACTOR = 0.95


def dnp_risk_factor(recent_logs: list[dict], exp_minutes: float | None = None) -> float:
    """Pénalité pour un motif DNP que le flux ESPN n'a pas encore reflété.
    `recent_logs` du plus récent au plus ancien, avec la clé minutes.
    `exp_minutes` (minutes attendues) : s'il est fourni et que le dernier
    match a été joué avec des minutes normales, RETURNED_FACTOR."""
    if not recent_logs:
        return 1.0
    last3 = recent_logs[:3]
    dnp = sum(1 for log in last3 if (log.get("minutes") or 0) == 0)
    if (dnp and exp_minutes is not None and exp_minutes > 0
            and (last3[0].get("minutes") or 0) >= RETURNED_MINUTES_SHARE * exp_minutes):
        return RETURNED_FACTOR
    if len(last3) < 3:
        return 0.55 if dnp == len(last3) and dnp >= 1 else 1.0
    if dnp == 3:
        return 0.30
    if dnp == 2:
        return 0.55
    if dnp == 1:
        return 0.75 if (last3[0].get("minutes") or 0) == 0 else 0.90
    return 1.0


# Minutes réduites au dernier match joué (sortie sur blessure, gêne, temps de
# jeu limité) : part des minutes attendues → facteur. Mesure sur 4 saisons
# (2022-23 à 2025-26, joueurs à 20+ TTFL, hors back-to-back), présence au
# match suivant rapportée à celle d'un joueur à 90 % ou plus de ses minutes
# (94,2 %) : moins de 40 % des minutes → 43 % (0,46) ; 40-60 % → 76 % (0,81) ;
# 60-75 % → 90 % (0,95) ; 75-90 % → 93 % (0,99). L'écart final du match
# (large victoire ou défaite) ne change presque rien. Ces taux comptent
# aussi les absences qu'ESPN annonce ensuite (joueur alors écarté de toute
# façon) : le facteur est donc prudent pour un joueur non signalé.
LOW_MINUTES_FACTORS = ((0.40, 0.50), (0.60, 0.80), (0.75, 0.95))   # (part max exclue, facteur)


def low_minutes_factor(recent_logs: list[dict], exp_minutes: float | None) -> float:
    """`recent_logs` du plus récent au plus ancien. 1.0 si le dernier match
    est une absence (voir dnp_risk_factor) ou joué à 75 % ou plus."""
    if not recent_logs or not exp_minutes or exp_minutes <= 0:
        return 1.0
    minutes = recent_logs[0].get("minutes") or 0
    if minutes <= 0:
        return 1.0
    share = minutes / exp_minutes
    for limit, factor in LOW_MINUTES_FACTORS:
        if share < limit:
            return factor
    return 1.0


def _b2b(is_b2b_second: bool, exp_minutes: float, base: float | None = None) -> float:
    """`base` = projection de base du joueur (TTFL attendu) ; None → palier
    selon les minutes seulement."""
    if not is_b2b_second:
        return 1.0
    if base is not None and base >= 40.0:
        return B2B_REST_STAR_40
    if exp_minutes >= B2B_REST_MIN_MINUTES or (base is not None and base >= 35.0):
        return B2B_REST_STARTER
    return B2B_REST_OTHERS


def p_play(*, injury_status: str | None, recent_logs: list[dict],
           is_b2b_second: bool, exp_minutes: float) -> float:
    return play_probability(injury_status) * dnp_risk_factor(recent_logs) * _b2b(is_b2b_second, exp_minutes)


def parse_return_date(value) -> date | None:
    """Date de retour ESPN (`players.injury_return_date`, texte ISO) ou None."""
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def quarantined(*, injury_status: str | None, night: date | None, return_date: date | None,
                days_ahead: int | None) -> bool:
    """Règle « aucun risque » : le joueur est écarté de `night`.

    - forfait pour la saison ;
    - date de retour connue : jusqu'à INJURY_SAFETY_DAYS jours après elle,
      que le statut soit encore affiché ou non (ESPN retire le joueur de sa
      liste le jour de son retour : `daily_sync` garde alors la date) ;
    - statut signalé sans date : sur les INJURY_SAFETY_DAYS premiers jours.
    """
    if injury_status == "Out For Season":
        return True
    if return_date is not None and night is not None:
        return night < return_date + timedelta(days=INJURY_SAFETY_DAYS)
    return bool(injury_status) and days_ahead is not None and days_ahead <= INJURY_SAFETY_DAYS


def tonight_p_play(*, injury_status: str | None, recent_logs: list[dict], is_b2b_second: bool,
                   exp_minutes: float, night: date | None = None, return_date: date | None = None,
                   base: float | None = None) -> float:
    """Le soir même : tout statut signalé (même « Probable », même inconnu)
    écarte le joueur, comme la quarantaine de retour ; sinon motif DNP
    récent et repos de back-to-back."""
    if injury_status or quarantined(injury_status=None, night=night, return_date=return_date, days_ahead=0):
        return 0.0
    return (dnp_risk_factor(recent_logs, exp_minutes) * low_minutes_factor(recent_logs, exp_minutes)
            * _b2b(is_b2b_second, exp_minutes, base))


def future_p_play(*, injury_status: str | None, availability_rate: float,
                  is_b2b_second: bool, exp_minutes: float, night: date | None = None,
                  return_date: date | None = None, days_ahead: int | None = None,
                  base: float | None = None) -> float:
    """Soirées futures : joueur écarté (0) par la règle « aucun risque »
    (`quarantined`). Sinon, taux de présence récent."""
    if quarantined(injury_status=injury_status, night=night, return_date=return_date, days_ahead=days_ahead):
        return 0.0
    return availability_rate * _b2b(is_b2b_second, exp_minutes, base)
