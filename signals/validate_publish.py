"""Fail the publish if the rebuilt signals page is incomplete or unsafe to ship."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent
PAGE = ROOT / "index.html"
HOME = ROOT.parent / "index.html"
SIGNALS = ROOT / "data" / "processed" / "signals.json"
FETCH = ROOT / "data" / "raw" / "fetch_log.json"
LOGO = ROOT / "assets" / "primary-logo-neon.png"
HOME_START = "<!-- signals-home:start -->"
HOME_END = "<!-- signals-home:end -->"
HOME_KEYS = ["global_market", "us_economy", "euro_economy"]

REQUIRED = [
    "global_market",
    "us_economy",
    "euro_economy",
    "asia_market",
    "crypto",
    "fear_greed",
    "inflation",
    "labor",
    "financial_conditions",
    "dollar",
]
NAMES = [
    "Global Market Signal",
    "US Economic Signal",
    "Euro Area Signal",
    "Asian Market Signal",
    "Crypto Signal",
    "Fear and Greed Signal",
    "Inflation Pressure Signal",
    "US Labor Market Signal",
    "Financial Conditions Signal",
    "US Dollar Signal",
]
# About 13% of the ~62 sources. A handful of transient misses can keep cache;
# a broad outage must not replace the live page.
MAX_FAILED_SOURCES = 8
BEA_FILE = "bea_t10101_qoq_saar.json"


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    if not PAGE.exists():
        fail("signals/index.html is missing")
    if not LOGO.exists() or LOGO.stat().st_size < 1000:
        fail("neon logo is missing or too small")
    html = PAGE.read_text()
    if "Example · not published" in html or "(example)" in html or "Example page for review" in html:
        fail("review-only wording is still on the page")
    if "Global Signal Index" not in html and "Global Signal <em>Index</em>" not in html:
        fail("headline is missing")
    if "/signals/assets/primary-logo-neon.png" not in html:
        fail("logo path is not rooted at /signals/")
    for name in NAMES:
        if name not in html:
            fail(f"page is missing {name}")
    if "Not investment advice" not in html:
        fail("legal disclaimer is missing")

    signals = json.loads(SIGNALS.read_text())
    for key in REQUIRED:
        row = signals.get(key)
        if not isinstance(row, dict) or row.get("value") is None or not row.get("as_of"):
            fail(f"signal {key} is missing a value or as-of date")

    if not HOME.exists():
        fail("homepage index.html is missing")
    home = HOME.read_text()
    if HOME_START not in home or HOME_END not in home:
        fail("homepage is missing signals-home markers")
    home_block = home.split(HOME_START, 1)[1].split(HOME_END, 1)[0]
    if 'href="/signals/"' not in home_block or "See more" not in home_block:
        fail("homepage is missing the See more link to /signals/")
    for key in HOME_KEYS:
        row = signals[key]
        name = {
            "global_market": "Global Market Signal",
            "us_economy": "US Economic Signal",
            "euro_economy": "Euro Area Signal",
        }[key]
        value = f"{row['value']:.1f}"
        if name not in home_block:
            fail(f"homepage is missing {name}")
        if value not in home_block:
            fail(f"homepage is missing the current {name} value")
        if row["regime"] not in home_block:
            fail(f"homepage is missing the current {name} regime")
        if 'class="gauge' not in home_block:
            fail("homepage is missing the signal dials")

    fetch = json.loads(FETCH.read_text())
    files = fetch.get("files") or {}
    failed = []
    for name, entry in files.items():
        if entry.get("ok"):
            continue
        note = str(entry.get("note") or "")
        if name == BEA_FILE and "BEA_API_KEY not set" in note:
            print("BEA_API_KEY is not set; keeping the cached BEA GDP file")
            continue
        failed.append(name)
    print(f"sources {len(files)} failed {len(failed)}")
    if failed:
        print("failed sources:", ", ".join(sorted(failed)))
    if len(failed) > MAX_FAILED_SOURCES:
        fail(f"{len(failed)} sources failed; keeping the previous published page")
    print("publish checks passed")


if __name__ == "__main__":
    main()
