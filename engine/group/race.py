"""Règles de la course du groupe : contrôle du x2 et statut mensuel."""
from datetime import date


def check_x2(prev_total: int, new_total: int, score: int, is_x2: bool, tolerance: int = 3) -> bool:
    """Le total a-t-il bougé de score × (2 si x2, sinon 1), à `tolerance` près ?
    TrashTalk : total = somme des picks, x2 compris, rien d'autre."""
    return abs((new_total - prev_total) - score * (2 if is_x2 else 1)) <= tolerance


def month_x2_status(declared: str | None, read_x2_dates: list[date]) -> tuple[str, str, list[str]]:
    """(status, source, avertissements) du x2 d'un membre pour un mois.
    Un x2 relevé l'emporte sur la déclaration."""
    if read_x2_dates:
        warnings = []
        if len(set(read_x2_dates)) > 1:
            month = min(read_x2_dates).strftime("%m/%Y")
            warnings.append(f"deux x2 relevés en {month} : "
                            + ", ".join(d.isoformat() for d in sorted(set(read_x2_dates))))
        return "used", "read", warnings
    if declared:
        return declared, "declared", []
    return "unused", "read", []
