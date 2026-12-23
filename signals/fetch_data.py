"""Download every raw input for the signals splash example into data/raw/.

Sources: FRED CSV (St. Louis Fed, which redistributes BLS, BEA, Fed, Treasury,
EIA, ICE BofA and others), BEA API (GDP growth), Eurostat dissemination API,
ECB Data Portal, Yahoo Finance chart JSON (Euro Stoxx 50 and crypto price
history), and CoinGecko public API (crypto cross-check).

Daily-refresh behaviour:
- Every file is downloaded fresh on every run.
- If a download fails, the previous cached copy is kept and the failure is logged.
- Yahoo Finance returning HTTP 429 to curl is retried once through yfinance.
- Every download is logged with status, bytes and sha256 in data/raw/fetch_log.json.
"""
import hashlib, json, os, subprocess, time
from datetime import datetime, timezone
from pathlib import Path

RAW = Path(__file__).parent / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

FRED = ["UNRATE","PAYEMS","CPIAUCSL","CPILFESL","PCEPILFE","INDPRO","FEDFUNDS","GDPC1",
        "T10Y3M","T10Y2Y","ICSA","CCSA","NFCI","STLFSI4","BAMLH0A0HYM2","BAMLC0A0CM","VIXCLS",
        "DTWEXBGS","SP500","DGS10","DFII10","T10YIE","WALCL","M2SL","BAMLHE00EHYIOAS","ECBDFR",
        "DEXUSEU","CP0000EZ19M086NEST","USREC",
        # timely inputs added for the daily refresh of the monthly macro signals
        "WEI","T5YIE","GASREGW",
        # Nikkei 225 official closes (cross-check and gap fill for the Asian Market Signal)
        "NIKKEI225"]
URLS = {f"fred_{s}.csv": f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}" for s in FRED}
URLS.update({
    "estat_une_rt_m.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?geo=EA21&sex=T&age=TOTAL&s_adj=SA&unit=PC_ACT&sinceTimePeriod=1995-01",
    "estat_sts_inpr_m.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/sts_inpr_m?geo=EA21&indic_bt=PRD&nace_r2=B-D&s_adj=SCA&unit=I21&sinceTimePeriod=1990-01",
    "estat_namq_10_gdp.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/namq_10_gdp?geo=EA21&na_item=B1GQ&unit=CLV_I15&s_adj=SCA&sinceTimePeriod=1995-Q1",
    "estat_ei_bssi_m_r2.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/ei_bssi_m_r2?geo=EA21&indic=BS-ESI-I&s_adj=SA&sinceTimePeriod=1990-01",
    "estat_hicp_full.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/prc_hicp_minr?format=JSON&geo=EA&coicop18=TOTAL&unit=I15&sinceTimePeriod=1996-01",
    "ecb_10y.csv": "https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y?format=csvdata&startPeriod=2004-09-01",
    "ecb_dfr.csv": "https://data-api.ecb.europa.eu/service/data/FM/D.U2.EUR.4F.KR.DFR.LEV?format=csvdata&startPeriod=1999-01-01",
})
YF = {"%5EGSPC": "^GSPC", "%5ESTOXX50E": "^STOXX50E", "BTC-USD": "BTC-USD", "ETH-USD": "ETH-USD", "%5EVIX": "^VIX"}
# Asian Market Signal inputs (Yahoo Finance daily history)
ASIA_YF = {"%5EN225": "^N225", "%5EHSI": "^HSI", "000001.SS": "000001.SS", "%5EKS11": "^KS11",
           "%5ETWII": "^TWII", "%5ESTI": "^STI", "%5EBSESN": "^BSESN"}
YF.update(ASIA_YF)
for s in YF:
    URLS[f"yf_{s}.json"] = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1=0&period2=1900000000&interval=1d"
for s in ASIA_YF:
    URLS[f"yf_{s}.json"] = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?period1=0&period2=1900000000&interval=1d"
    # Recent intraday bars: Yahoo's daily bars sometimes leave the close empty for the last
    # few sessions. The last intraday print of a finished session is used only to fill such gaps.
    URLS[f"yfintra_{s}.json"] = f"https://query1.finance.yahoo.com/v8/finance/chart/{s}?range=1mo&interval=5m"
for c in ["bitcoin", "ethereum"]:
    URLS[f"cg_{c}_365.json"] = f"https://api.coingecko.com/api/v3/coins/{c}/market_chart?vs_currency=usd&days=365&interval=daily"
if os.environ.get("BEA_API_KEY"):
    URLS["bea_t10101_qoq_saar.json"] = ("https://apps.bea.gov/api/data/?UserID=" + os.environ["BEA_API_KEY"] +
        "&method=GetData&DataSetName=NIPA&TableName=T10101&Frequency=Q&Year=ALL&ResultFormat=JSON")

def get(url, dest, ua):
    code = "000"
    for attempt in range(3):
        p = subprocess.run(["curl", "-s", "-m", "90", "-A", ua, "-o", str(dest), "-w", "%{http_code}", url], capture_output=True, text=True)
        code = p.stdout.strip()
        if code == "200":
            return code
        if code in ("403", "404"):
            return code
        time.sleep(3)
    return code

def yf_fallback(sym_enc: str, dest: Path) -> bool:
    """Rebuild a Yahoo chart JSON with yfinance when the direct chart endpoint returns 429."""
    try:
        import yfinance as yf
        h = yf.Ticker(YF[sym_enc]).history(period="max", interval="1d", auto_adjust=False)
        if h.empty:
            return False
        ts = [int(t.timestamp()) for t in h.index]
        closes = [None if (v != v) else float(v) for v in h["Close"].tolist()]
        payload = {"chart": {"result": [{"meta": {"exchangeTimezoneName": str(h.index.tz)}, "timestamp": ts,
                                         "indicators": {"quote": [{"close": closes}]}}], "error": None}}
        dest.write_text(json.dumps(payload))
        return True
    except Exception as e:  # noqa
        print("yfinance fallback failed", sym_enc, e)
        return False

ASIA_CLOSE_LOCAL = {  # local time at which the cash session ends; a quote stamped at/after it is the close
    "%5EN225": ("Asia/Tokyo", (15, 30)), "%5EHSI": ("Asia/Hong_Kong", (16, 0)), "000001.SS": ("Asia/Shanghai", (15, 0)),
    "%5EKS11": ("Asia/Seoul", (15, 30)), "%5ETWII": ("Asia/Taipei", (13, 30)), "%5ESTI": ("Asia/Singapore", (17, 0)),
    "%5EBSESN": ("Asia/Kolkata", (15, 30)),
}


def archive_asian_closes(log):
    """Keep a running archive of each Asian index's official closing price (Yahoo meta.regularMarketPrice),
    recorded only once that session has finished. Yahoo sometimes leaves daily-bar closes empty for
    recent sessions and later drops them, so the archive preserves closes we have already seen."""
    from datetime import datetime as dt
    from zoneinfo import ZoneInfo
    path = RAW / "asia_close_archive.json"
    arch = json.loads(path.read_text()) if path.exists() else {}
    notes = {}
    for sym, (tzname, (hh, mm)) in ASIA_CLOSE_LOCAL.items():
        f = RAW / f"yf_{sym}.json"
        if not f.exists():
            continue
        try:
            meta = json.loads(f.read_text())["chart"]["result"][0]["meta"]
            px, t = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
            if px is None or t is None:
                continue
            local = dt.fromtimestamp(int(t), ZoneInfo(tzname))
            final = local.weekday() < 5 and (local.hour, local.minute) >= (hh, mm)
            if final:
                arch.setdefault(sym, {})[local.date().isoformat()] = float(px)
                notes[sym] = {"session": local.date().isoformat(), "close": float(px), "recorded": True}
            else:
                notes[sym] = {"session": local.date().isoformat(), "recorded": False, "reason": "session not finished at quote time"}
        except Exception as e:  # noqa
            notes[sym] = {"recorded": False, "reason": str(e)}
    path.write_text(json.dumps(arch, indent=2, sort_keys=True))
    log["asia_close_archive"] = notes


def main():
    log = {"retrieved_at": datetime.now(timezone.utc).isoformat(), "files": {}}
    for name, url in URLS.items():
        dest = RAW / name
        tmp = RAW / (name + ".tmp")
        ua = "Mozilla/5.0" if name.startswith(("yf_", "yfintra_")) else "curl/8.0"
        code = get(url, tmp, ua)
        via = "direct"
        ok = code == "200" and tmp.exists() and tmp.stat().st_size > 0
        if ok and name.endswith(".csv") and tmp.read_text(errors="ignore").lstrip().startswith("<"):
            ok = False
        if ok and name.endswith(".json"):
            try:
                j = json.loads(tmp.read_text())
                if isinstance(j, dict) and ("error" in j and j["error"]) and "chart" not in j:
                    ok = False
            except Exception:
                ok = False
        if not ok and name.startswith("yf_"):
            sym = name[3:-5]
            if yf_fallback(sym, tmp):
                ok, via = True, "yfinance"
        if ok:
            tmp.replace(dest)
        elif tmp.exists():
            tmp.unlink()
        safe_url = url.replace(os.environ.get("BEA_API_KEY", "__none__"), "REDACTED")
        entry = {"url": safe_url, "http": code, "ok": ok, "via": via if ok else None,
                 "kept_previous_cache": (not ok) and dest.exists()}
        if dest.exists():
            b = dest.read_bytes()
            entry.update(bytes=len(b), sha256=hashlib.sha256(b).hexdigest(),
                         cached_mtime=datetime.fromtimestamp(dest.stat().st_mtime, timezone.utc).isoformat())
        log["files"][name] = entry
        print(name, code, ("ok " + via) if ok else ("FAILED, kept cache" if dest.exists() else "FAILED, no cache"))
    archive_asian_closes(log)
    if "bea_t10101_qoq_saar.json" not in URLS:
        log["files"]["bea_t10101_qoq_saar.json"] = {"ok": False, "note": "BEA_API_KEY not set; kept previous cache",
                                                   "kept_previous_cache": (RAW / "bea_t10101_qoq_saar.json").exists()}
    (RAW / "fetch_log.json").write_text(json.dumps(log, indent=2))
    return log

if __name__ == "__main__":
    main()
