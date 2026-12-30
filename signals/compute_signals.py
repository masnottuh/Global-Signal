"""Compute GlobalSignal's own composite signals for the signals splash example.

Common method for every composite:
  1. Turn each input series into a meaningful reading (a level, a change, a
     return, a spread, a drawdown ...).
  2. Give it a sign so that a higher value always means "more of what the
     signal measures" (a stronger economy, more inflation pressure, calmer
     markets ...).
  3. Convert to a z-score against that component's own history: rolling
     10-year window (min 5 years) for monthly macro data, rolling 5-year
     window (min 2 years) for daily/weekly market data, expanding window
     (min 3 years) for crypto.
  4. Average the available z-scores with equal weights (a signal needs at
     least its stated minimum number of components).
  5. Map the average through the standard normal CDF and multiply by 100.
     50 = in line with the component histories; above 50 = stronger / more
     pressure / calmer than usual; below 50 = the opposite.
Missing observations stay missing; nothing is interpolated.
"""
from __future__ import annotations

import json
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)

import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Daily-refresh cutoffs, derived from the clock so every run uses the latest complete data.
# GS_NOW (ISO timestamp; naive = Pacific time) overrides the clock for testing only.
def _now():
    env = os.environ.get("GS_NOW")
    if env:
        t = pd.Timestamp(env)
        return (t.tz_localize("America/Los_Angeles") if t.tzinfo is None else t).to_pydatetime()
    return datetime.now(ZoneInfo("America/Los_Angeles"))

NOW = _now()
TODAY = pd.Timestamp(NOW.date())


def last_complete_us_session(now) -> pd.Timestamp:
    """Today's US session once the 16:00 ET cash close has passed (weekdays); otherwise the previous weekday.

    Dec 29, 2026 fix: this used to wait until 16:15 ET (13:15 PT), so the 1:05-1:10 PM PT
    after-close refresh always stopped at the previous session."""
    et = now.astimezone(ZoneInfo("America/New_York"))
    d = pd.Timestamp(et.date())
    if d.day_of_week < 5 and (et.hour, et.minute) >= (16, 0):
        return d
    return d - pd.offsets.BDay(1)


def last_complete_crypto_day(now) -> pd.Timestamp:
    """Crypto daily bars close at 00:00 UTC; the last complete bar is the previous UTC day."""
    return pd.Timestamp(now.astimezone(timezone.utc).date()) - pd.Timedelta(days=1)


LAST_COMPLETE_SESSION = last_complete_us_session(NOW)
LAST_CRYPTO_DAY = last_complete_crypto_day(NOW)


def last_complete_asian_session(now) -> pd.Timestamp:
    """Asian cash sessions all finish by the India close (15:30 IST). A session counts as complete
    from 16:15 IST on a weekday; before that (or on a weekend) the previous weekday's session."""
    ist = now.astimezone(ZoneInfo("Asia/Kolkata"))
    d = pd.Timestamp(ist.date())
    if d.day_of_week < 5 and (ist.hour, ist.minute) >= (16, 15):
        return d
    return d - pd.offsets.BDay(1)


LAST_ASIAN_SESSION = last_complete_asian_session(NOW)


def phi(z):
    if z is None or (isinstance(z, float) and np.isnan(z)):
        return np.nan
    return 0.5 * (1.0 + erf(float(z) / sqrt(2.0)))


# ---------------------------------------------------------------- loaders
def fred(series: str) -> pd.Series:
    df = pd.read_csv(RAW / f"fred_{series}.csv")
    df.columns = ["date", "value"]
    s = pd.Series(pd.to_numeric(df["value"], errors="coerce").values, index=pd.to_datetime(df["date"]), name=series)
    return s.dropna()


def estat(fname: str, **filters) -> pd.Series:
    d = json.loads((RAW / fname).read_text())
    dims, sizes = d["id"], d["size"]
    strides = [1] * len(sizes)
    for i in range(len(sizes) - 2, -1, -1):
        strides[i] = strides[i + 1] * sizes[i + 1]
    base = 0
    for i, dm in enumerate(dims):
        if dm == "time":
            continue
        idx = d["dimension"][dm]["category"]["index"]
        key = filters.get(dm, list(idx.keys())[0] if len(idx) == 1 else None)
        if key is None:
            raise ValueError(f"{fname}: need filter for {dm}: {list(idx)}")
        base += idx[key] * strides[i]
    tindex = d["dimension"]["time"]["category"]["index"]
    tstride = strides[dims.index("time")]
    vals = {int(k): v for k, v in d["value"].items()}
    out = {}
    for t, pos in tindex.items():
        v = vals.get(base + pos * tstride)
        if v is None:
            continue
        if "Q" in t:
            ts = pd.Period(t, freq="Q").end_time.normalize()
        else:
            ts = pd.Period(t, freq="M").end_time.normalize()
        out[ts] = float(v)
    return pd.Series(out).sort_index()


def ecb(fname: str) -> pd.Series:
    df = pd.read_csv(RAW / fname)
    s = pd.Series(pd.to_numeric(df["OBS_VALUE"], errors="coerce").values, index=pd.to_datetime(df["TIME_PERIOD"]))
    return s.dropna().sort_index()


def yahoo(sym: str) -> pd.Series:
    d = json.loads((RAW / f"yf_{sym}.json").read_text())
    res = d["chart"]["result"][0]
    tz = res["meta"].get("exchangeTimezoneName", "UTC")
    idx = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(tz).tz_localize(None).normalize()
    s = pd.Series(res["indicators"]["quote"][0]["close"], index=idx, dtype="float64")
    s = s[~s.index.duplicated(keep="last")].dropna()
    cutoff = LAST_CRYPTO_DAY if sym in ("BTC-USD", "ETH-USD") else LAST_COMPLETE_SESSION
    return s[s.index <= cutoff]


# Dec 29, 2026 fix: FRED publishes the S&P 500 and VIX closes with a lag (often the next day),
# while Yahoo Finance carries the same closes right after the bell. Dates FRED has not posted yet
# are filled from Yahoo, but only when Yahoo matches FRED on the latest dates both have, so a
# mismatched Yahoo series (for example an unsettled VIX print) is never mixed in.
SAME_DAY_FILL: dict[str, dict] = {}


def fred_with_same_day_close(series: str, yf_sym: str) -> pd.Series:
    base = fred(series)
    try:
        y = yahoo(yf_sym)
    except Exception:
        return base
    y = y[y.index.day_of_week < 5]
    last = base.index.max()
    newer = y[(y.index > last) & (y.index <= LAST_COMPLETE_SESSION)]
    info = {"fred_last": str(last.date()), "filled_dates": [], "yahoo_checked": True}
    SAME_DAY_FILL[series] = info
    if newer.empty:
        return base
    both = pd.concat([base.rename("f"), y.rename("y")], axis=1, sort=True).dropna().tail(3)
    tol = 0.0005 * both["f"].abs() + 0.011
    if len(both) < 3 or ((both["f"] - both["y"]).abs() > tol).any():
        info["yahoo_checked"] = False
        return base
    info["filled_dates"] = [str(d.date()) for d in newer.index]
    return pd.concat([base, newer]).sort_index()


def bea_gdp_saar() -> pd.Series:
    d = json.loads((RAW / "bea_t10101_qoq_saar.json").read_text())
    rows = [r for r in d["BEAAPI"]["Results"]["Data"] if r["LineNumber"] == "1"]
    out = {}
    for r in rows:
        try:
            out[pd.Period(r["TimePeriod"], freq="Q").end_time.normalize()] = float(r["DataValue"].replace(",", ""))
        except ValueError:
            pass
    return pd.Series(out).sort_index()


# ---------------------------------------------------------------- helpers
def monthly(s: pd.Series) -> pd.Series:
    s = s.copy()
    s.index = pd.to_datetime(s.index) + pd.offsets.MonthEnd(0)
    s = s[~s.index.duplicated(keep="last")]
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="ME"))


def m_change(level: pd.Series, periods: int, kind: str) -> pd.Series:
    s = monthly(level)
    shifted = s.shift(periods)
    complete = s.notna().rolling(periods + 1, min_periods=periods + 1).sum() == periods + 1
    out = (s - shifted) if kind == "diff" else 100.0 * (s / shifted - 1.0)
    return out.where(complete)


def gdp_monthly(gdp_q: pd.Series) -> pd.Series:
    """QoQ annualised growth computed from the quarterly level, assigned to the quarter's 3 months."""
    g = 100.0 * ((gdp_q / gdp_q.shift(1)) ** 4 - 1.0)
    parts = {}
    for q_end, v in g.dropna().items():
        q_end = q_end + pd.offsets.MonthEnd(0)
        for m in (q_end - pd.offsets.MonthEnd(2), q_end - pd.offsets.MonthEnd(1), q_end):
            parts[m] = v
    return pd.Series(parts).sort_index()


def assign_quarter(saar_q: pd.Series) -> pd.Series:
    parts = {}
    for q_end, v in saar_q.items():
        q_end = q_end + pd.offsets.MonthEnd(0)
        for m in (q_end - pd.offsets.MonthEnd(2), q_end - pd.offsets.MonthEnd(1), q_end):
            parts[m] = v
    return pd.Series(parts).sort_index()


def bdays(s: pd.Series) -> pd.Series:
    s = s[s.index.day_of_week < 5]
    return s.dropna()  # trading-day observations only; holidays are absent, not gaps


def caldays(s: pd.Series) -> pd.Series:
    return s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"))


def zroll(x: pd.Series, window: int, minp: int) -> pd.Series:
    mu = x.rolling(window, min_periods=minp).mean()
    sd = x.rolling(window, min_periods=minp).std(ddof=1)
    z = (x - mu) / sd
    return z.mask(sd == 0, 0.0)


def zexp(x: pd.Series, minp: int) -> pd.Series:
    mu = x.expanding(min_periods=minp).mean()
    sd = x.expanding(min_periods=minp).std(ddof=1)
    return ((x - mu) / sd).mask(sd == 0, 0.0)


def composite(components: dict[str, pd.Series], min_components: int) -> pd.DataFrame:
    z = pd.DataFrame(components).sort_index()
    n = z.notna().sum(axis=1)
    cz = z.mean(axis=1, skipna=True).where(n >= min_components)
    score = cz.map(phi) * 100.0
    out = z.add_prefix("z_")
    out["n_components"] = n
    out["composite_z"] = cz
    out["score"] = score
    return out


def label(score: float, bands: list[tuple[float, str]]) -> str:
    """bands: list of (upper_exclusive, label) ascending; last label for the rest."""
    for upper, lab in bands[:-1]:
        if score < upper:
            return lab
    return bands[-1][1]


def five_band(names):  # <40, 40-47.5, 47.5-52.5, 52.5-60, >=60 style
    return [(40, names[0]), (47.5, names[1]), (52.5, names[2]), (60, names[3]), (float("inf"), names[4])]


ECON_BANDS = [(40, "Contraction"), (60, "Slowdown"), (float("inf"), "Expansion")]


def pack(df: pd.DataFrame, bands, freq: str, history_years: float = 10) -> dict:
    s = df["score"].dropna()
    last = s.index[-1]
    val = float(s.iloc[-1])
    prev_target = last - pd.Timedelta(days=30 if freq != "M" else 31)
    prev = s[s.index <= prev_target]
    prev_val = float(prev.iloc[-1]) if len(prev) else None
    hist = s[s.index >= last - pd.Timedelta(days=int(history_years * 365.25))]
    return {
        "value": round(val, 1),
        "regime": label(val, bands),
        "as_of": last.strftime("%Y-%m-%d"),
        "prev_value": round(prev_val, 1) if prev_val is not None else None,
        "change_1m": round(val - prev_val, 1) if prev_val is not None else None,
        "n_components": int(df.loc[last, "n_components"]),
        "history": [[d.strftime("%Y-%m-%d"), round(float(v), 2)] for d, v in hist.items()],
    }


def daily_as_of(res: dict, inputs: dict[str, pd.Series]) -> dict:
    """Monthly signals are recomputed on every daily refresh from the latest release of each input
    (methodology unchanged). Dec 29, 2026 (Sam: "all signals should be updated daily"): the as-of
    date is the date of that daily computation; the latest month the composite covers and the
    latest data date of each input are recorded alongside it."""
    res["data_month"] = res["as_of"]
    res["as_of"] = str(TODAY.date())
    res["computed_on"] = str(TODAY.date())
    res["input_data_dates"] = {k: v.dropna().index.max().strftime("%Y-%m") for k, v in inputs.items()}
    return res


# ---------------------------------------------------------------- signals
def us_economy() -> tuple[dict, pd.DataFrame]:
    gdp = assign_quarter(bea_gdp_saar())
    comp_raw = {
        "gdp": gdp,
        "unemployment": -m_change(fred("UNRATE"), 3, "diff"),
        "payrolls": m_change(fred("PAYEMS"), 3, "diff"),
        "cpi": -m_change(fred("CPIAUCSL"), 3, "pct"),
        "fedfunds": -m_change(fred("FEDFUNDS"), 3, "diff"),
        "ip": m_change(fred("INDPRO"), 3, "pct"),
    }
    df = pd.DataFrame(comp_raw).sort_index()
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="ME"))
    z = {k: zroll(df[k], 120, 60) for k in comp_raw}
    out = composite(z, 4)
    out = out[out.index <= monthly(fred("UNRATE")).dropna().index.max()]
    res = pack(out, ECON_BANDS, "M")
    gdp_q = bea_gdp_saar()
    daily_as_of(res, {"gdp": gdp_q, "unemployment": fred("UNRATE"), "payrolls": fred("PAYEMS"),
                     "cpi": fred("CPIAUCSL"), "fedfunds": fred("FEDFUNDS"), "ip": fred("INDPRO")})
    res["input_data_dates"]["gdp"] += f" ({gdp_q.index.max().to_period('Q')})"
    res["components"] = component_table(out, {
        "gdp": "Real GDP growth (quarterly, annualised)",
        "unemployment": "Unemployment rate, 3-month change (inverted)",
        "payrolls": "Nonfarm payrolls, 3-month change",
        "cpi": "CPI-U, 3-month % change (inverted)",
        "fedfunds": "Fed funds rate, 3-month change (inverted)",
        "ip": "Industrial production, 3-month % change",
    })
    return res, out


def euro_economy() -> tuple[dict, pd.DataFrame]:
    gdp_q = estat("estat_namq_10_gdp.json", geo="EA21")
    une = estat("estat_une_rt_m.json", geo="EA21")
    ip = estat("estat_sts_inpr_m.json", geo="EA21")
    esi = estat("estat_ei_bssi_m_r2.json", geo="EA21")
    hicp = estat("estat_hicp_full.json")
    dfr = monthly(fred("ECBDFR"))
    comp_raw = {
        "gdp": gdp_monthly(gdp_q),
        "unemployment": -m_change(une, 3, "diff"),
        "ip": m_change(ip, 3, "pct"),
        "esi": monthly(esi),
        "hicp": -m_change(hicp, 3, "pct"),
        "dfr": -m_change(dfr, 3, "diff"),
    }
    df = pd.DataFrame(comp_raw).sort_index()
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="ME"))
    z = {k: zroll(df[k], 120, 60) for k in comp_raw}
    out = composite(z, 4)
    # latest month = latest month with euro area unemployment/ESI etc; keep months where composite exists
    out = out[out["score"].notna()]
    # Do not report a month in which only sentiment/prices exist: require the latest month to have >= 4 comps
    res = pack(out, ECON_BANDS, "M")
    daily_as_of(res, {"gdp": gdp_q, "unemployment": une, "ip": ip, "esi": esi, "hicp": hicp, "dfr": dfr})
    res["components"] = component_table(out, {
        "gdp": "Euro area real GDP growth (quarterly, annualised)",
        "unemployment": "Euro area unemployment rate, 3-month change (inverted)",
        "ip": "Euro area industrial production, 3-month % change",
        "esi": "European Commission Economic Sentiment Indicator (level)",
        "hicp": "Euro area HICP, 3-month % change (inverted)",
        "dfr": "ECB deposit facility rate, 3-month change (inverted)",
    })
    res["latest_months"] = {k: (monthly(v).dropna().index.max().strftime("%Y-%m")) for k, v in
                            {"gdp": gdp_q, "unemployment": une, "ip": ip, "esi": esi, "hicp": hicp, "dfr": dfr}.items()}
    return res, out


def component_table(out: pd.DataFrame, names: dict[str, str]) -> list[dict]:
    last = out["score"].dropna().index[-1]
    rows = []
    for k, lab in names.items():
        col = f"z_{k}"
        v = out.loc[last, col] if col in out else np.nan
        rows.append({"id": k, "label": lab, "z": None if pd.isna(v) else round(float(v), 2)})
    return rows


def global_market() -> tuple[dict, pd.DataFrame]:
    spx = bdays(fred_with_same_day_close("SP500", "%5EGSPC"))
    stoxx = bdays(yahoo("%5ESTOXX50E"))
    btc = yahoo("BTC-USD")
    vix = bdays(fred_with_same_day_close("VIXCLS", "%5EVIX"))
    hy_us = bdays(fred("BAMLH0A0HYM2"))
    hy_eu = bdays(fred("BAMLHE00EHYIOAS"))
    btc_b = btc[btc.index.day_of_week < 5]
    def trend(x):
        return 100 * (x / x.rolling(200, min_periods=200).mean() - 1)
    comps = {
        "spx_trend": zroll(trend(spx), 1260, 504),
        "stoxx_trend": zroll(trend(stoxx), 1260, 504),
        "btc_trend": zroll(trend(btc_b), 1260, 504),
        "vix": -zroll(vix, 1260, 504),
        "hy_us": -zroll(hy_us, 756, 504),
        "hy_eu": -zroll(hy_eu, 756, 504),
    }
    # End on the latest completed session that actually has market data, so holidays
    # (e.g. Dec 25) or late source updates do not create a carried-forward reading dated on a closed day.
    observed = max(x[x.index <= LAST_COMPLETE_SESSION].index.max() for x in (spx, stoxx, vix, hy_us, hy_eu))
    cal = pd.bdate_range(pd.Timestamp("2008-01-01"), observed)
    comps = {k: v.reindex(v.index.union(cal)).sort_index().ffill(limit=5).reindex(cal) for k, v in comps.items()}
    out = composite(comps, 4)
    # carry the last value of slower series is NOT done; instead allow components to be missing on a day only if
    # the component itself is missing. HY OAS has a short history (from Dec 2023) so min 2y of z history.
    out = out[out["score"].notna()]
    bands = five_band(["Stressed", "Soft", "Mixed", "Firm", "Strong"])
    res = pack(out, bands, "D", history_years=5)
    res["components"] = component_table(out, {
        "spx_trend": "S&P 500 vs its 200-day average",
        "stoxx_trend": "Euro Stoxx 50 vs its 200-day average",
        "btc_trend": "Bitcoin vs its 200-day average",
        "vix": "VIX level (inverted)",
        "hy_us": "US high-yield credit spread (inverted)",
        "hy_eu": "Euro high-yield credit spread (inverted)",
    })
    res["component_last_dates"] = {
        "spx": str(spx.index.max().date()), "stoxx": str(yahoo("%5ESTOXX50E").index.max().date()),
        "btc": str(btc.index.max().date()), "vix": str(vix.index.max().date()),
        "hy_us": str(fred("BAMLH0A0HYM2").index.max().date()), "hy_eu": str(fred("BAMLHE00EHYIOAS").index.max().date()),
    }
    res["same_day_fill"] = {k: v for k, v in SAME_DAY_FILL.items()}
    return res, out


def crypto() -> tuple[dict, pd.DataFrame]:
    btc = caldays(yahoo("BTC-USD"))
    eth = caldays(yahoo("ETH-USD"))
    ret = np.log(btc).diff()
    ethbtc = eth / btc
    comps = {
        "btc_trend": zexp(100 * (btc / btc.rolling(200, min_periods=200).mean() - 1), 1095),
        "eth_trend": zexp(100 * (eth / eth.rolling(200, min_periods=200).mean() - 1), 1095),
        "btc_mom90": zexp(100 * (btc / btc.shift(90) - 1), 1095),
        "btc_vol": -zexp(ret.rolling(30, min_periods=30).std() * np.sqrt(365), 1095),
        "btc_drawdown": zexp(100 * (btc / btc.rolling(365, min_periods=365).max() - 1), 1095),
        "ethbtc_mom": zexp(100 * (ethbtc / ethbtc.shift(90) - 1), 1095),
    }
    out = composite(comps, 4)
    out = out[out["score"].notna()]
    bands = five_band(["Deep drawdown", "Weak", "Neutral", "Firm", "Strong"])
    res = pack(out, bands, "D", history_years=5)
    res["components"] = component_table(out, {
        "btc_trend": "Bitcoin vs its 200-day average",
        "eth_trend": "Ether vs its 200-day average",
        "btc_mom90": "Bitcoin 90-day return",
        "btc_vol": "Bitcoin 30-day realised volatility (inverted)",
        "btc_drawdown": "Bitcoin distance below its 1-year high",
        "ethbtc_mom": "Ether/Bitcoin 90-day change (breadth)",
    })
    res["btc_close"] = round(float(btc.dropna().iloc[-1]), 0)
    res["eth_close"] = round(float(eth.dropna().iloc[-1]), 0)
    return res, out


def inflation() -> tuple[dict, pd.DataFrame]:
    comp_raw = {
        "cpi": m_change(fred("CPIAUCSL"), 3, "pct"),
        "core_cpi": m_change(fred("CPILFESL"), 3, "pct"),
        "core_pce": m_change(fred("PCEPILFE"), 3, "pct"),
        "breakeven": monthly(fred("T10YIE")),
        "hicp_ea": m_change(estat("estat_hicp_full.json"), 3, "pct"),
    }
    df = pd.DataFrame(comp_raw).sort_index()
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="ME"))
    z = {k: zroll(df[k], 120, 60) for k in comp_raw}
    out = composite(z, 4)
    out = out[out["score"].notna()]
    bands = five_band(["Cool", "Soft", "Moderate", "Firm", "Hot"])
    res = pack(out, bands, "M")
    daily_as_of(res, {"cpi": fred("CPIAUCSL"), "core_cpi": fred("CPILFESL"), "core_pce": fred("PCEPILFE"),
                      "breakeven": fred("T10YIE"), "hicp_ea": estat("estat_hicp_full.json")})
    res["components"] = component_table(out, {
        "cpi": "US CPI-U, 3-month % change",
        "core_cpi": "US core CPI, 3-month % change",
        "core_pce": "US core PCE price index, 3-month % change",
        "breakeven": "US 10-year breakeven inflation rate (monthly average)",
        "hicp_ea": "Euro area HICP, 3-month % change",
    })
    cpi = fred("CPIAUCSL")
    res["cpi_yoy"] = round(float(100 * (cpi.iloc[-1] / cpi.iloc[-13] - 1)), 2) if len(cpi) > 13 else None
    return res, out


def labor() -> tuple[dict, pd.DataFrame]:
    icsa = fred("ICSA")
    ccsa = fred("CCSA")
    claims_m = monthly(icsa.resample("ME").mean())
    cc_m = monthly(ccsa.resample("ME").mean())
    comp_raw = {
        "unemployment": -monthly(fred("UNRATE")),
        "payrolls": m_change(fred("PAYEMS"), 3, "diff"),
        "claims": -claims_m,
        "continued": -cc_m,
        "u_change": -m_change(fred("UNRATE"), 3, "diff"),
    }
    df = pd.DataFrame(comp_raw).sort_index()
    df = df.reindex(pd.date_range(df.index.min(), df.index.max(), freq="ME"))
    z = {k: zroll(df[k], 120, 60) for k in comp_raw}
    out = composite(z, 4)
    out = out[out["score"].notna()]
    bands = five_band(["Weak", "Soft", "Balanced", "Firm", "Strong"])
    res = pack(out, bands, "M")
    daily_as_of(res, {"unemployment": fred("UNRATE"), "payrolls": fred("PAYEMS"), "claims": icsa,
                      "continued": ccsa, "u_change": fred("UNRATE")})
    res["components"] = component_table(out, {
        "unemployment": "Unemployment rate level (inverted)",
        "payrolls": "Nonfarm payrolls, 3-month change",
        "claims": "Initial jobless claims, monthly average (inverted)",
        "continued": "Continued jobless claims, monthly average (inverted)",
        "u_change": "Unemployment rate, 3-month change (inverted)",
    })
    res["claims_last_week"] = str(icsa.index.max().date())
    return res, out


def financial_conditions() -> tuple[dict, pd.DataFrame]:
    idx_end = LAST_COMPLETE_SESSION
    nfci = fred("NFCI")
    hy = fred("BAMLH0A0HYM2")
    ig = fred("BAMLC0A0CM")
    real10 = fred("DFII10")
    curve = fred("T10Y3M")
    walcl = fred("WALCL")
    comps = {
        "nfci": -zroll(nfci, 260, 104),          # weekly, 5-year window
        "hy": -zroll(hy, 756, 504),
        "ig": -zroll(ig, 756, 504),
        "real10": -zroll(real10, 1260, 504),
        "curve": zroll(curve, 1260, 504),
        "fed_bs": zroll(100 * (walcl / walcl.shift(52) - 1), 260, 104),  # weekly
    }
    observed = max(x[x.index <= idx_end].index.max() for x in (hy, ig, real10, curve))
    cal = pd.bdate_range(pd.Timestamp("2000-01-03"), observed)
    # Weekly series (NFCI, Fed balance sheet) are carried forward to later business days,
    # which matches their publication schedule; limit 10 business days.
    comps = {k: v.reindex(v.index.union(cal)).sort_index().ffill(limit=10).reindex(cal) for k, v in comps.items()}
    out = composite(comps, 4)
    out = out[out["score"].notna()]
    bands = five_band(["Tight", "Somewhat tight", "Neutral", "Somewhat easy", "Easy"])
    res = pack(out, bands, "D", history_years=5)
    res["components"] = component_table(out, {
        "nfci": "Chicago Fed National Financial Conditions Index (inverted)",
        "hy": "US high-yield credit spread (inverted)",
        "ig": "US investment-grade credit spread (inverted)",
        "real10": "10-year real (TIPS) yield (inverted)",
        "curve": "10-year minus 3-month Treasury spread",
        "fed_bs": "Fed balance sheet, 1-year % change",
    })
    return res, out


def dollar() -> tuple[dict, pd.DataFrame]:
    d = bdays(fred("DTWEXBGS"))
    comps = {
        "level_trend": zroll(100 * (d / d.rolling(200, min_periods=200).mean() - 1), 1260, 504),
        "chg_3m": zroll(100 * (d / d.shift(63) - 1), 1260, 504),
        "chg_12m": zroll(100 * (d / d.shift(252) - 1), 1260, 504),
    }
    cal = pd.bdate_range(pd.Timestamp("2007-01-01"), d.index.max())
    comps = {k: v.reindex(v.index.union(cal)).sort_index().ffill(limit=5).reindex(cal) for k, v in comps.items()}
    out = composite(comps, 2)
    out = out[out["score"].notna()]
    bands = five_band(["Weak", "Soft", "Neutral", "Firm", "Strong"])
    res = pack(out, bands, "D", history_years=5)
    res["components"] = component_table(out, {
        "level_trend": "Broad dollar vs its 200-day average",
        "chg_3m": "Broad dollar, 3-month % change",
        "chg_12m": "Broad dollar, 12-month % change",
    })
    res["dollar_index"] = round(float(d.dropna().iloc[-1]), 2)
    res["dollar_history"] = [[str(k.date()), round(float(v), 3)] for k, v in d.dropna().iloc[-1260:].items()]
    return res, out


# ---------------------------------------------------------------- Asian Market Signal
ASIA_INDICES = {  # Yahoo symbol (file key) -> display name
    "%5EN225": "Nikkei 225 (Japan)",
    "%5EHSI": "Hang Seng (Hong Kong)",
    "000001.SS": "Shanghai Composite (China)",
    "%5EKS11": "KOSPI (South Korea)",
    "%5ETWII": "Taiwan Weighted",
    "%5ESTI": "Straits Times (Singapore)",
    "%5EBSESN": "Sensex (India)",
}


def _yahoo_chart(fname: str):
    d = json.loads((RAW / fname).read_text())
    res = d["chart"]["result"][0]
    tz = res["meta"].get("exchangeTimezoneName", "UTC")
    idx = pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(tz).tz_localize(None).normalize()
    return res, idx


def asia_index(sym: str) -> tuple[pd.Series, dict]:
    """Daily closes for one Asian index, cut at the last completed Asian session.
    Priority: Yahoo daily-bar close > recorded official close (archive / FRED NIKKEI225)
    > last intraday print of that finished session (only fills gaps Yahoo left empty)."""
    res, idx = _yahoo_chart(f"yf_{sym}.json")
    daily = pd.Series(res["indicators"]["quote"][0]["close"], index=idx, dtype="float64")
    daily = daily[~daily.index.duplicated(keep="last")]
    daily = daily[daily.index.day_of_week < 5]
    src = pd.Series("yahoo_daily", index=daily.index).where(daily.notna())

    official = {}
    arch_path = RAW / "asia_close_archive.json"
    if arch_path.exists():
        official.update({pd.Timestamp(k): float(v) for k, v in json.loads(arch_path.read_text()).get(sym, {}).items()})
    if sym == "%5EN225" and (RAW / "fred_NIKKEI225.csv").exists():
        for k, v in fred("NIKKEI225").items():
            official.setdefault(k, float(v))
    for day, v in official.items():
        if day in daily.index and pd.isna(daily.loc[day]):
            daily.loc[day] = v
            src.loc[day] = "official_close"

    intra_path = RAW / f"yfintra_{sym}.json"
    if intra_path.exists():
        ires, iidx = _yahoo_chart(intra_path.name)
        ic = pd.Series(ires["indicators"]["quote"][0]["close"], index=iidx, dtype="float64").dropna()
        last = ic.groupby(ic.index).last()
        for day, v in last.items():
            if day.day_of_week >= 5:
                continue
            if day not in daily.index:
                daily.loc[day] = float(v)
                src.loc[day] = "intraday_last_print"
            elif pd.isna(daily.loc[day]):
                daily.loc[day] = float(v)
                src.loc[day] = "intraday_last_print"
        daily = daily.sort_index()
        src = src.sort_index()

    daily = daily[daily.index <= LAST_ASIAN_SESSION].sort_index()
    src = src.reindex(daily.index)
    last_day = daily.dropna().index.max()
    recent = src[(src.index >= last_day - pd.Timedelta(days=10))].dropna()
    info = {"last_date": str(last_day.date()),
            "recent_close_sources": {str(k.date()): v for k, v in recent.items()},
            "last_close": round(float(daily.dropna().iloc[-1]), 2)}
    return daily, info


def asia_market() -> tuple[dict, pd.DataFrame]:
    series, infos = {}, {}
    for sym in ASIA_INDICES:
        series[sym], infos[sym] = asia_index(sym)
    comps = {}
    for sym, x in series.items():
        x = x.dropna()
        trend = 100 * (x / x.rolling(200, min_periods=200).mean() - 1)
        mom = 100 * (x / x.shift(63) - 1)
        comps[f"{sym}_trend"] = zroll(trend, 1260, 504)
        comps[f"{sym}_mom3m"] = zroll(mom, 1260, 504)
    observed = min(max(v.dropna().index.max() for v in series.values()), LAST_ASIAN_SESSION)
    cal = pd.bdate_range(pd.Timestamp("2000-01-03"), observed)
    # Local holidays differ by market; carry a closed market's last reading for up to 5 business days.
    comps = {k: v.reindex(v.index.union(cal)).sort_index().ffill(limit=5).reindex(cal) for k, v in comps.items()}
    out = composite(comps, 10)
    out = out[out["score"].notna()]
    bands = five_band(["Stressed", "Soft", "Mixed", "Firm", "Strong"])
    res = pack(out, bands, "D", history_years=5)
    names = {}
    for sym, nm in ASIA_INDICES.items():
        names[f"{sym}_trend"] = f"{nm} vs its 200-day average"
        names[f"{sym}_mom3m"] = f"{nm}, 3-month % change"
    res["components"] = component_table(out, names)
    res["indices"] = {ASIA_INDICES[k]: v for k, v in infos.items()}
    res["last_complete_asian_session_cutoff"] = str(LAST_ASIAN_SESSION.date())
    return res, out


# ---------------------------------------------------------------- Fear and Greed Signal
def fear_greed() -> tuple[dict, pd.DataFrame]:
    """GlobalSignal's own risk-appetite composite (not CNN's Fear & Greed Index). Low = fear, high = greed."""
    vix = bdays(fred_with_same_day_close("VIXCLS", "%5EVIX"))
    spx = bdays(fred_with_same_day_close("SP500", "%5EGSPC"))
    hy = bdays(fred("BAMLH0A0HYM2"))
    ig = bdays(fred("BAMLC0A0CM"))
    btc_c = caldays(yahoo("BTC-USD"))
    btc_mom = 100 * (btc_c / btc_c.shift(90) - 1)
    btc_mom = btc_mom[btc_mom.index.day_of_week < 5]
    comps = {
        "vix": -zroll(vix, 1260, 504),
        "spx_trend": zroll(100 * (spx / spx.rolling(200, min_periods=200).mean() - 1), 1260, 504),
        "spx_mom3m": zroll(100 * (spx / spx.shift(63) - 1), 1260, 504),
        "hy": -zroll(hy, 756, 504),
        "hy_ig": -zroll((hy - ig).dropna(), 756, 504),
        "btc_mom90": zroll(btc_mom, 1260, 504),
    }
    observed = max(x[x.index <= LAST_COMPLETE_SESSION].index.max() for x in (vix, spx, hy, ig))
    cal = pd.bdate_range(pd.Timestamp("2008-01-01"), observed)
    comps = {k: v.reindex(v.index.union(cal)).sort_index().ffill(limit=5).reindex(cal) for k, v in comps.items()}
    out = composite(comps, 4)
    out = out[out["score"].notna()]
    bands = five_band(["Extreme fear", "Fear", "Neutral", "Greed", "Extreme greed"])
    res = pack(out, bands, "D", history_years=5)
    res["components"] = component_table(out, {
        "vix": "VIX level (inverted: high VIX = fear)",
        "spx_trend": "S&P 500 vs its 200-day average",
        "spx_mom3m": "S&P 500, 3-month % change",
        "hy": "US high-yield credit spread (inverted)",
        "hy_ig": "High-yield minus investment-grade spread (inverted)",
        "btc_mom90": "Bitcoin 90-day return",
    })
    return res, out


def main():
    results = {}
    frames = {}
    for key, fn in [("global_market", global_market), ("us_economy", us_economy), ("euro_economy", euro_economy),
                    ("crypto", crypto), ("inflation", inflation), ("labor", labor),
                    ("financial_conditions", financial_conditions), ("dollar", dollar),
                    ("asia_market", asia_market), ("fear_greed", fear_greed)]:
        res, df = fn()
        results[key] = res
        frames[key] = df
        df.to_csv(OUT / f"{key}.csv", index_label="date")
        print(f"{key:22s} {res['value']:6.1f}  {res['regime']:16s} as of {res['as_of']}  comps {res['n_components']}  1m chg {res['change_1m']}")
        for c in res["components"]:
            print(f"      {c['label'][:70]:70s} z={c['z']}")
    (OUT / "signals.json").write_text(json.dumps(results, indent=2))
    meta = {"computed_at": datetime.now(timezone.utc).isoformat(),
            "last_complete_us_session": str(LAST_COMPLETE_SESSION.date()),
            "last_complete_crypto_day": str(LAST_CRYPTO_DAY.date()),
            "last_complete_asian_session": str(LAST_ASIAN_SESSION.date())}
    (OUT / "compute_meta.json").write_text(json.dumps(meta, indent=2))
    print("cutoffs:", meta)


if __name__ == "__main__":
    main()
