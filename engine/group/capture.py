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
2. Clique sur l'onglet « {month_label} » de la page équipe, attends 2 secondes, appelle get_page_text.
3. Pour chacune de ces fiches, dans l'ordre : navigue dessus, clique sur « Decks joués », attends 1 seconde, appelle get_page_text.
{fiches}
4. Ferme l'onglet que tu as créé.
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


def to_dump(texts: list[str]) -> dict:
    dump: dict = {"general": None, "month": None, "fiches": {}}
    for t in texts:
        url = next((l[5:] for l in t.splitlines() if l.startswith("URL: ")), "")
        if "ttpl=" in url:
            dump["fiches"][int(url.split("ttpl=")[1].split("&")[0])] = _body(t)
        elif "tpl=team" in url:
            key = "general" if "Classement général" in t else "month"
            dump[key] = _body(t)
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


def capture(month_label: str) -> dict:
    """Lance la session Claude qui pilote Chrome et renvoie les pages capturées."""
    # Le cron a un PATH minimal : chemin de claude par CLAUDE_BIN, PATH, ou ~/.local/bin.
    claude = os.environ.get("CLAUDE_BIN") or shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    res = subprocess.run(
        [claude, "-p", "--chrome", "--model", MODEL, "--output-format", "stream-json", "--verbose",
         "--allowedTools", TOOLS, "--", build_prompt(month_label)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT_S)
    return to_dump(page_texts(res.stdout.splitlines()))
