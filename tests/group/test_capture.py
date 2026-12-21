import json
from datetime import date

import pytest

from engine.group.capture import DumpPages, MEMBER_IDS, build_prompt, failure_cause, login_warning, page_texts, to_dump

GENERAL = "Title: Dashboard\nURL: https://fantasy.trashtalk.co/?tpl=team\n---\nClassement général de l'équipe.\n776\nLeMaritime\n"
MONTH = "Title: Dashboard\nURL: https://fantasy.trashtalk.co/?tpl=team\n---\nDécembre\n1\nsowbiba\n524 pts\n"
FICHE = ("Title: Dashboard\nURL: https://fantasy.trashtalk.co/?tpl=halloffame&ttpl=33692\n---\n"
         "Date Joueur TTFL x2\n13-12-2026 Darius Acuff Jr. 54\n\nTab Context:\n- x")


def _stream(*texts):
    lines = ["Warning: no stdin data received in 3s"]
    for t in texts:
        lines.append(json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": [{"type": "text", "text": t}]}]}}))
    return lines


def test_page_texts_ne_garde_que_les_pages_trashtalk():
    texts = page_texts(_stream("Created new tab", GENERAL, MONTH, FICHE))
    assert len(texts) == 3


def test_to_dump_reconnait_les_pages():
    dump = to_dump([GENERAL, MONTH, FICHE])
    assert "Classement général" in dump["general"]
    assert "524 pts" in dump["month"]
    assert "Darius Acuff Jr. 54" in dump["fiches"][33692]
    assert "Tab Context" not in dump["fiches"][33692]


def test_dump_pages():
    pages = DumpPages(to_dump([GENERAL, FICHE]))
    text, links = pages.team("general")
    assert "LeMaritime" in text and links == MEMBER_IDS
    with pytest.raises(LookupError):
        pages.team("month")
    assert pages.fiche(74292) == ""


def test_prompt_cite_les_6_fiches_et_le_mois():
    p = build_prompt("Décembre")
    assert "« Décembre »" in p and all(f"ttpl={i}" in p for i in MEMBER_IDS.values())


def test_resultats_groupes_par_browser_batch():
    batch = ("[computer] Clicked\n" + MONTH.rstrip("\n") + "\n6\nObskurt\n307 pts"
             "[navigate] Navigated to https://fantasy.trashtalk.co/?tpl=halloffame&ttpl=33692[find] 8 elements\n"
             "[get_page_text] " + FICHE)
    dump = to_dump(page_texts(_stream(batch)))
    assert dump["month"].rstrip().endswith("307 pts")
    assert "Darius Acuff Jr. 54" in dump["fiches"][33692]
    assert "[navigate]" not in dump["month"]


DECK_CUR = "Title: Dashboard\nURL: https://fantasy.trashtalk.co/?tpl=team\n---\nDeck 9\nDeck 8\nClassement decks courant\n1\nfafane\n0 pts\n"
DECK_PREV = "Title: Dashboard\nURL: https://fantasy.trashtalk.co/?tpl=team\n---\nDeck 9\nDeck 8\n1\nLeMaritime\n223 pts\n"


def test_to_dump_onglets_deck_par_position():
    dump = to_dump([GENERAL, DECK_CUR, DECK_PREV, MONTH, FICHE])
    assert "Classement decks courant" in dump["deck_current"]
    assert "223 pts" in dump["deck_previous"]
    assert "524 pts" in dump["month"]


def test_to_dump_ignore_une_page_relue_deux_fois():
    dump = to_dump([GENERAL, DECK_CUR, DECK_CUR, DECK_PREV, MONTH])
    assert "223 pts" in dump["deck_previous"] and "524 pts" in dump["month"]


def test_to_dump_sequence_douteuse_pas_de_deck_ni_de_mois():
    # Deux pages sans repère : impossible de savoir laquelle est le mois.
    dump = to_dump([GENERAL, DECK_PREV, MONTH])
    assert dump["deck_current"] is None and dump["deck_previous"] is None and dump["month"] is None
    assert dump["warnings"]


def test_to_dump_ancien_format_mois_seul():
    dump = to_dump([GENERAL, MONTH])
    assert "524 pts" in dump["month"] and dump["deck_current"] is None


def test_prompt_demande_les_deux_onglets_deck():
    p = build_prompt("Décembre")
    assert "Deck" in p and p.index("Deck") < p.index("« Décembre »")


def test_failure_cause_connexion_claude_expiree():
    out = json.dumps({"type": "assistant", "error": "authentication_failed", "message": {"content": [
        {"type": "text", "text": "Failed to authenticate: this login reached its time limit and cannot be renewed."}]}})
    assert "connexion Claude Code expirée" in failure_cause(out)


def test_failure_cause_extension_chrome_absente():
    out = "\n".join(_stream("Browser extension is not connected. Please ensure the Claude browser extension is installed"))
    assert "extension Claude in Chrome" in failure_cause(out)


def test_failure_cause_inconnue():
    assert failure_cause("\n".join(_stream("Created new tab"))) is None


def test_to_dump_sans_page_garde_la_cause():
    assert to_dump([], failure="x")["failure"] == "x"
    assert to_dump([GENERAL])["failure"] is None


STATUS = "Login method: Claude Max account\nSign-in ends: between 2027-01-16 and 2027-01-19 (2027-01-19T09:02:35.010Z)\n"


def test_login_warning_prend_la_premiere_date_de_fin():
    assert login_warning(STATUS, date(2027, 1, 8)) is None  # 8 jours
    w = login_warning(STATUS, date(2027, 1, 9))  # 7 jours
    assert "16/01" in w and "7 jour(s)" in w and "claude auth login" in w


def test_login_warning_date_unique_ou_absente():
    assert "0 jour(s)" in login_warning("Sign-in ends: 2027-01-16\n", date(2027, 1, 16))
    assert login_warning("Login method: API key\n", date(2027, 1, 16)) is None
