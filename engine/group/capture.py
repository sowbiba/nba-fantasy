"""Capture des pages TrashTalk dans le Chrome de l'utilisateur, via une
session Claude sans fenêtre (`claude -p --chrome`) qui pilote l'extension
Claude in Chrome. Le Chromium automatisé (Playwright) est refusé par la
vérification Cloudflare de TrashTalk (14/12/2026) ; le Chrome de
l'utilisateur, déjà connecté, ne l'est pas.

Le texte des pages est repris tel quel dans les résultats de l'outil
`get_page_text` (flux stream-json), jamais réécrit par le modèle.
"""
import json
import os
import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

# Identifiants TrashTalk des 6 membres (liens « ttpl= » de la page équipe,
# relevés le 14/12/2026). Un nouveau membre se lit sur la page équipe.
MEMBER_IDS = {"LeMaritime": 33692, "Tirouze": 74292, "sowbiba": 142431,
              "Flavablazer": 148076, "fafane": 70336, "Obskurt": 142409}
TEAM_URL = "https://fantasy.trashtalk.co/?tpl=team"
FICHE_URL = "https://fantasy.trashtalk.co/?tpl=halloffame&ttpl={}"
TOOLS = ",".join(f"mcp__claude-in-chrome__{t}" for t in (
    "tabs_context_mcp", "tabs_create_mcp", "navigate", "get_page_text", "find", "computer",
    "browser_batch", "tabs_close_mcp"))
MODEL = "haiku"
TIMEOUT_S = 600


def build_prompt(month_label: str) -> str:
    fiches = "\n".join(f"   - {FICHE_URL.format(i)}" for i in MEMBER_IDS.values())
    return f"""Avec les outils Claude in Chrome, dans un NOUVEL onglet (ne touche à aucun autre onglet) :
1. Va sur {TEAM_URL} et appelle get_page_text.
2. Sur la page équipe, clique sur le PREMIER onglet dont le nom commence par « Deck » (deck en cours), attends 2 secondes, appelle get_page_text.
3. Clique sur le DEUXIÈME onglet « Deck » (deck précédent), attends 2 secondes, appelle get_page_text.
4. Clique sur l'onglet « {month_label} », attends 2 secondes, appelle get_page_text.
5. Pour chacune de ces fiches, dans l'ordre : navigue dessus, clique sur « Decks joués », attends 1 seconde, appelle get_page_text.
{fiches}
6. Ferme l'onglet que tu as créé.
Ne clique sur rien d'autre (aucun pari, aucun pick, aucune publicité). Réponds seulement OK."""


def page_texts(stream_lines) -> list[str]:
    """Textes renvoyés par get_page_text (pages TrashTalk) dans le flux stream-json."""
    out = []
    for line in stream_lines:
        try:
            d = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            continue
        if d.get("type") != "user":
            continue
        for c in d.get("message", {}).get("content", []):
            if not isinstance(c, dict) or c.get("type") != "tool_result":
                continue
            cont = c.get("content")
            text = cont if isinstance(cont, str) else "".join(
                x.get("text", "") for x in cont or [] if isinstance(x, dict))
            # Un résultat browser_batch enchaîne plusieurs actions : une page
            # par « Title: … URL: … », coupée au marqueur d'action suivant.
            for seg in re.split(r"(?=Title: )", text):
                if "URL: https://fantasy.trashtalk.co/" in seg:
                    out.append(_body(seg))
    return out


_ACTION = re.compile(r"\[(?:navigate|find|computer|get_page_text|tabs_\w+|javascript_tool\w*|read_page)[^\]]*\]")


def _body(text: str) -> str:
    text = text.split("\nTab Context:")[0]
    m = _ACTION.search(text)
    return text[:m.start()] if m else text


CURRENT_DECK_MARK = "Classement decks courant"


# Causes d'échec reconnues dans la sortie de `claude -p` (21/12/2026 : les deux
# relevés de la nuit avaient échoué, l'un Chrome fermé, l'autre connexion
# Claude expirée, sous le même message).
_FAILURES = (
    (("authentication_failed", "Failed to authenticate"),
     "connexion Claude Code expirée : relancer `claude auth login`"),
    (("Browser extension is not connected",),
     "extension Claude in Chrome non connectée : ouvrir Chrome et vérifier l'extension"),
)


def failure_cause(output: str) -> str | None:
    """Cause d'un relevé vide, lue dans la sortie brute de `claude -p`."""
    for marks, cause in _FAILURES:
        if any(m in output for m in marks):
            return cause
    return None


def to_dump(texts: list[str], failure: str | None = None) -> dict:
    """Range les pages capturées. Les onglets Deck et du mois ont le même texte
    et la même URL : ils sont reconnus par leur ordre (prompt), seul le deck en
    cours portant un repère. Séquence douteuse → ni deck ni mois, plutôt que
    de risquer d'écrire un total de deck comme total du mois."""
    dump: dict = {"general": None, "deck_current": None, "deck_previous": None, "month": None,
                  "fiches": {}, "warnings": [], "failure": failure}
    tabs: list[str] = []
    for t in texts:
        url = next((l[5:] for l in t.splitlines() if l.startswith("URL: ")), "")
        if "ttpl=" in url:
            dump["fiches"][int(url.split("ttpl=")[1].split("&")[0])] = _body(t)
        elif "tpl=team" in url:
            if "Classement général" in t:
                dump["general"] = _body(t)
            elif not tabs or tabs[-1] != _body(t):  # page relue deux fois
                tabs.append(_body(t))
    marks = [CURRENT_DECK_MARK in t for t in tabs]
    if len(tabs) == 3 and not any(marks[1:]):
        dump["deck_current"], dump["deck_previous"], dump["month"] = tabs
    elif len(tabs) == 1 and not marks[0]:
        dump["month"] = tabs[0]
    elif tabs:
        dump["warnings"].append(f"onglets Deck / mois : {len(tabs)} pages dans un ordre inattendu, ignorées")
    return dump


class DumpPages:
    """Pages déjà capturées (TTPages de engine/jobs/group_sync.py)."""

    def __init__(self, dump: dict):
        self.dump = dump

    def team(self, tab: str) -> tuple[str, dict[str, int]]:
        text = self.dump.get(tab)
        if text is None:
            raise LookupError(f"page équipe « {tab} » absente de la capture")
        return text, MEMBER_IDS

    def fiche(self, tt_id: int) -> str:
        return self.dump["fiches"].get(tt_id, "")


LOGIN_WARN_DAYS = 7


def login_warning(status_text: str, today: date) -> str | None:
    """Avertissement quand la connexion Claude Code finit dans 7 jours ou moins
    (sortie de `claude auth status --text`). Une connexion dure environ un mois
    et ne se prolonge pas ; le jeton d'un an de `claude setup-token` coupe
    l'intégration Chrome. La ligne donne une ou deux dates : la première compte."""
    line = next((l for l in status_text.splitlines() if l.startswith("Sign-in ends")), "")
    ends = sorted(date.fromisoformat(d) for d in re.findall(r"\d{4}-\d{2}-\d{2}", line))
    if not ends or (left := (ends[0] - today).days) > LOGIN_WARN_DAYS:
        return None
    return (f"connexion Claude Code : fin le {ends[0]:%d/%m} ({max(left, 0)} jour(s)), "
            "relancer `claude auth login`")


def _claude_bin() -> str:
    # Le cron a un PATH minimal : chemin de claude par CLAUDE_BIN, PATH, ou ~/.local/bin.
    return os.environ.get("CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude")


def check_login(today: date) -> str | None:
    """login_warning sur la connexion de ce PC ; None si l'état est illisible."""
    try:
        res = subprocess.run([_claude_bin(), "auth", "status", "--text"], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return login_warning(res.stdout, today)


def capture(month_label: str) -> dict:
    """Lance la session Claude qui pilote Chrome et renvoie les pages capturées."""
    claude = _claude_bin()
    res = subprocess.run(
        [claude, "-p", "--chrome", "--model", MODEL, "--output-format", "stream-json", "--verbose",
         "--allowedTools", TOOLS, "--", build_prompt(month_label)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT_S)
    texts = page_texts(res.stdout.splitlines())
    return to_dump(texts, None if texts else failure_cause(res.stdout + res.stderr))
