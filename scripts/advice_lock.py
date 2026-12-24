"""Put the published advice back for the last 12 hours before a deadline.

    python scripts/advice_lock.py LIVE_DIR

LIVE_DIR holds the last run's `fpl/` and `reports/` from the live-data branch.
Run after `fplscout refresh`. If the advice is final (record.locked_advice), its
files are restored and `locked=true` goes to GITHUB_OUTPUT, so the workflow
skips making new advice. Otherwise nothing is touched.

A locked run saves no newer player prices either, so the saved ones are from
when the advice was made. The user's own moves cannot change the advice in this
window: FPL shows them only after the deadline.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from fplscout.record import locked_advice

ROOT = Path(__file__).resolve().parents[1]


def restore(live: Path, root: Path, advice: dict, now: datetime) -> bool:
    """False, and nothing copied, if LIVE_DIR is not the run the advice came from."""
    meta = json.loads((live / "fpl" / "meta.json").read_text())
    if meta["model_version"] != advice["model_version"]:
        return False
    data = root / "site" / "public" / "data"
    shutil.copytree(live / "fpl", data, dirs_exist_ok=True)
    shutil.copytree(live / "reports", root / "data" / "reports", dirs_exist_ok=True)
    # checked just now, so the site must not call it stale
    (data / "meta.json").write_text(
        json.dumps({**meta, "generated_at": now.isoformat(timespec="seconds")}))
    return True


if __name__ == "__main__":
    now = datetime.now(UTC)
    con = duckdb.connect(str(ROOT / "data" / "fpl.duckdb"), read_only=True)
    advice = locked_advice(con, ROOT / "data" / "record", now)
    if advice and restore(Path(sys.argv[1]), ROOT, advice, now):
        print(f"GW{advice['gw']} advice from {advice['saved_at']} is final")
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            out.write("locked=true\n")
    else:
        print("not locked: making new advice")
