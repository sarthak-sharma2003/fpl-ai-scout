"""Match FPL players to their UEFA ids, for the posed photos on the pitch.

Only the English clubs in the Champions League have those photos. The result is
keyed by club, so a player who moves goes back to the Premier League headshot
instead of showing the old shirt. Run it once a season from the repo root:

    PYTHONPATH=ucl/src python scripts/posed_photos.py > site/src/lib/posedPhotos.json
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata

import httpx
from uclscout import feeds

# UEFA's club name -> FPL's short name
CLUBS = {
    "Arsenal": "ARS",
    "Aston Villa": "AVL",
    "Liverpool": "LIV",
    "Man City": "MCI",
    "Man Utd": "MUN",
}


def words(name: str) -> set[str]:
    name = name.replace("ø", "o").replace("Ø", "O").replace("’", "'")
    plain = unicodedata.normalize("NFKD", name)
    return set(re.findall(r"[a-z]+", plain.encode("ascii", "ignore").decode().lower()))


uefa: dict[str, list[tuple[set[str], int, str]]] = {}
for u in feeds.players():
    if u.team in CLUBS:
        name = u.full_name or u.name
        uefa.setdefault(CLUBS[u.team], []).append((words(name), u.id, name))

fpl = httpx.get("https://fantasy.premierleague.com/api/bootstrap-static/", timeout=30).json()
short = {t["id"]: t["short_name"] for t in fpl["teams"]}
out: dict[str, dict[str, int]] = {}
for e in fpl["elements"]:
    club = short[e["team"]]
    full = f"{e['first_name']} {e['second_name']}"
    mine = words(f"{full} {e['web_name']}")
    # Every word of UEFA's name has to be in FPL's, or the player keeps the headshot.
    # A single name has to be the one on the FPL shirt: Arsenal have two Gabriels.
    match = [
        (uid, name)
        for theirs, uid, name in uefa.get(club, [])
        if (theirs <= mine if len(theirs) > 1 else theirs == words(e["web_name"]))
    ]
    if len(match) == 1:
        out.setdefault(club, {})[str(e["code"])] = match[0][0]
        print(club, full, "=", match[0][1], file=sys.stderr)
ids = [uid for club in out.values() for uid in club.values()]
assert len(ids) == len(set(ids)), "one UEFA player matched two FPL players"
print(json.dumps(out, indent=1, sort_keys=True))
