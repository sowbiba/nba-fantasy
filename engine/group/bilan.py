"""Section « Face au groupe » du bilan du journal des choix (data/journal/bilan.py)."""
from statistics import median


def face_au_groupe(rows: list[dict]) -> list[str]:
    """Lignes markdown : par soirée notée, mon score face au meilleur et à la
    médiane des autres, avec les écarts cumulés. `rows` : group_picks joints
    à group_members (tt_id, pseudo, is_me, date, score, is_x2). x2 compté double."""
    by_night: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("score") is not None:
            by_night.setdefault(str(r["date"])[:10], []).append(r)
    out = ["## 4. Face au groupe", ""]
    cum_best = cum_med = 0.0
    for night in sorted(by_night):
        picks = by_night[night]
        me = next((p for p in picks if p["is_me"]), None)
        others = [p for p in picks if not p["is_me"]]
        if me is None or not others:
            continue
        pts = lambda p: p["score"] * (2 if p.get("is_x2") else 1)
        best = max(others, key=pts)
        med = median(pts(p) for p in others)
        cum_best += pts(me) - pts(best)
        cum_med += pts(me) - med
        out.append(f"- {night[8:]}/{night[5:7]} : moi {pts(me)} · meilleur {pts(best)} ({best['pseudo']}) · "
                   f"médiane {med:g} · cumul vs meilleur : {cum_best:+g} · vs médiane : {cum_med:g}")
    if len(out) == 2:
        out.append("Pas encore de soirée notée.")
    return out + [""]
