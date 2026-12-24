"""Exit 1 if either site is about to show data over a day old."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
old = []
for site, key in (("site", "generated_at"), ("ucl/site", "generatedAt")):
    made = datetime.fromisoformat(
        json.loads((ROOT / site / "public/data/meta.json").read_text())[key])
    print(site, made)
    if datetime.now(UTC) - made > timedelta(days=1):
        old.append(site)
raise SystemExit(bool(old))
