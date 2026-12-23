"""Daily refresh entry point for the Global Signal signals page.

Usage:  python3 refresh_daily.py

Each run:
  1. Downloads every source again (fetch_data.py): FRED, BEA GDP, Eurostat, ECB,
     Yahoo Finance (Euro Stoxx 50, BTC, ETH, seven Asian indices plus their recent
     intraday bars), FRED Nikkei 225, CoinGecko cross-check. Also records each Asian
     index's official close in data/raw/asia_close_archive.json once its session ends.
     A failed download keeps the previous cached copy and is logged.
  2. Recomputes all 10 signals (compute_signals.py). Date cut-offs come from the
     clock, so a later day automatically uses the latest complete session.
     Monthly signals keep their monthly methodology and pick up new releases.
  3. Compares each signal with the previous refresh and records what changed.
  4. Rebuilds signals/index.html and the homepage headline signals (build_page.py)
     with the last-refreshed timestamp.
  5. Appends one JSON line per run to logs/refresh_log.jsonl.

BEA_API_KEY is used only for BEA GDP. If the key is absent, the previous BEA
cache is kept. The scheduled GitHub Actions workflow publishes the rebuilt page.
"""
import hashlib, json, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
PY = sys.executable
PROC = ROOT / "data" / "processed"
LOGS = ROOT / "logs"
LOGS.mkdir(exist_ok=True)
KEYS = ["global_market", "us_economy", "euro_economy", "crypto", "inflation", "labor", "financial_conditions", "dollar",
        "asia_market", "fear_greed"]


def run(script):
    p = subprocess.run([PY, str(ROOT / script)], cwd=ROOT, capture_output=True, text=True, env=os.environ.copy())
    if p.returncode != 0:
        print(p.stdout, p.stderr)
        raise SystemExit(f"{script} failed with exit code {p.returncode}")
    return p.stdout


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16] if Path(path).exists() else None


def main():
    started = datetime.now(timezone.utc)
    prev_path = PROC / "signals.json"
    prev = json.loads(prev_path.read_text()) if prev_path.exists() else None
    log_path = LOGS / "refresh_log.jsonl"
    first_run = not log_path.exists()
    prev_raw = {f.name: sha(f) for f in sorted((ROOT / "data" / "raw").glob("*")) if not f.name.endswith(".tmp")}

    run("fetch_data.py")
    fetch = json.loads((ROOT / "data" / "raw" / "fetch_log.json").read_text())
    files = fetch["files"]
    failed = sorted(k for k, v in files.items() if not v.get("ok"))
    changed_sources = sorted(k for k in files if (ROOT / "data" / "raw" / k).exists()
                             and prev_raw.get(k) != sha(ROOT / "data" / "raw" / k))

    out = run("compute_signals.py")
    print("\n".join(l for l in out.splitlines() if "z=" not in l))
    cur = json.loads(prev_path.read_text())
    meta = json.loads((PROC / "compute_meta.json").read_text())

    signals = {}
    changed = []
    for k in KEYS:
        c = cur[k]
        p = prev.get(k) if prev else None
        diff = None if p is None else round(c["value"] - p["value"], 2)
        did_change = p is not None and (c["value"] != p["value"] or c["as_of"] != p["as_of"] or c["regime"] != p["regime"])
        if did_change:
            changed.append(k)
        signals[k] = {"value": c["value"], "regime": c["regime"], "as_of": c["as_of"],
                      "previous_value": None if p is None else p["value"],
                      "previous_as_of": None if p is None else p["as_of"],
                      "change_vs_previous_refresh": diff, "changed": did_change,
                      "n_components": c["n_components"]}

    status = {"refreshed_at": fetch["retrieved_at"], "first_run": first_run, "changed": changed}
    (PROC / "refresh_status.json").write_text(json.dumps(status, indent=2))
    run("build_page.py")

    finished = datetime.now(timezone.utc)
    entry = {
        "run_started_utc": started.isoformat(),
        "refreshed_at_utc": fetch["retrieved_at"],
        "refreshed_at_pt": datetime.fromisoformat(fetch["retrieved_at"]).astimezone(ZoneInfo("America/Los_Angeles")).isoformat(),
        "run_finished_utc": finished.isoformat(),
        "last_complete_us_session": meta["last_complete_us_session"],
        "last_complete_crypto_day": meta["last_complete_crypto_day"],
        "last_complete_asian_session": meta.get("last_complete_asian_session"),
        "sources_total": len(files), "sources_failed": failed,
        "sources_changed_since_previous_refresh": changed_sources,
        "signals_changed": changed,
        "signals": signals,
        "index_html_sha256": sha(ROOT / "index.html"),
    }
    with log_path.open("a") as f:
        f.write(json.dumps(entry) + "\n")
    print(f"refreshed {entry['refreshed_at_pt']}  sources {len(files)} failed {failed or 'none'}  "
          f"sources changed {len(changed_sources)}  signals changed {changed or 'none'}")


if __name__ == "__main__":
    main()
