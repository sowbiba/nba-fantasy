from engine.group.bilan import face_au_groupe


def _p(tt, pseudo, score, me=False, x2=False, d="2026-12-13"):
    return {"tt_id": tt, "pseudo": pseudo, "is_me": me, "date": d, "score": score, "is_x2": x2}


def test_face_au_groupe_une_soiree():
    rows = [_p(3, "sowbiba", 35, me=True), _p(1, "LeMaritime", 54), _p(2, "Tirouze", 31),
            _p(4, "Flavablazer", 35), _p(5, "fafane", 54), _p(6, "Obskurt", 35)]
    lines = "\n".join(face_au_groupe(rows))
    assert "meilleur 54 (LeMaritime)" in lines
    assert "médiane 35" in lines
    assert "vs médiane : 0" in lines


def test_x2_compte_double_et_soiree_non_notee_ignoree():
    rows = [_p(3, "sowbiba", 30, me=True, x2=True), _p(1, "LeMaritime", 50),
            _p(3, "sowbiba", None, me=True, d="2026-12-14"), _p(1, "LeMaritime", None, d="2026-12-14")]
    lines = "\n".join(face_au_groupe(rows))
    assert "moi 60" in lines
    assert "14/12" not in lines
