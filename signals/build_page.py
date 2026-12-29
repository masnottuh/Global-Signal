"""Build the static signals page and the homepage headline signals from data/processed/signals.json."""
import json
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).parent
S = json.loads((ROOT / "data" / "processed" / "signals.json").read_text())
FETCH = json.loads((ROOT / "data" / "raw" / "fetch_log.json").read_text())
META_C = json.loads((ROOT / "data" / "processed" / "compute_meta.json").read_text()) if (ROOT / "data" / "processed" / "compute_meta.json").exists() else {}
REFRESH = json.loads((ROOT / "data" / "processed" / "refresh_status.json").read_text()) if (ROOT / "data" / "processed" / "refresh_status.json").exists() else None

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt_day(iso):
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{MONTHS[d.month-1]} {d.day}, {d.year}"


def fmt_month(iso):
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{MONTHS[d.month-1]} {d.year}"


TONE = {  # regime -> tone
    "Stressed": "bad", "Soft": "weak", "Mixed": "mid", "Firm": "good", "Strong": "good",
    "Contraction": "bad", "Slowdown": "mid", "Expansion": "good",
    "Deep drawdown": "bad", "Weak": "bad", "Neutral": "mid",
    "Extreme fear": "bad", "Fear": "weak", "Greed": "good", "Extreme greed": "good",
    "Cool": "good", "Moderate": "mid", "Hot": "bad",
    "Balanced": "mid",
    "Tight": "bad", "Somewhat tight": "weak", "Somewhat easy": "good", "Easy": "good",
}

META = {
    "global_market": dict(
        name="Global Market Signal", short="Global Market", kind="dial", freq="Daily",
        desc="Combines US, European and crypto market trends with volatility and credit spreads into one 0–100 reading of global market conditions.",
        inputs=["S&P 500 vs 200-day average", "Euro Stoxx 50 vs 200-day average", "Bitcoin vs 200-day average",
                "VIX (inverted)", "US high-yield spread (inverted)", "Euro high-yield spread (inverted)"],
        sources="S&P Dow Jones Indices and Cboe via FRED; STOXX via Yahoo Finance; ICE BofA via FRED",
        scale=("Stressed", "Strong"), asof=lambda r: "Close of " + fmt_day(r["as_of"]),
    ),
    "us_economy": dict(
        name="US Economic Signal", short="US Economy", kind="dial", freq="Daily",
        desc="GlobalSignal's US Economic Health Index: six official US series, each scored against its own 10-year history and averaged.",
        inputs=["Real GDP", "Unemployment", "Payrolls", "CPI-U", "Fed funds rate", "Industrial production"],
        sources="BEA, BLS, Federal Reserve (H.15, G.17)",
        scale=("Contraction", "Expansion"), asof=lambda r: (fmt_day(r["as_of"]) + " (" + fmt_month(r["data_month"]) + " data)") if r.get("data_month") else fmt_month(r["as_of"]) + " data",
    ),
    "euro_economy": dict(
        name="Euro Area Signal", short="Euro Area", kind="dial", freq="Daily",
        desc="The same method as the US index, applied to the euro area: growth, jobs, industry, business sentiment, inflation and ECB policy.",
        inputs=["Real GDP", "Unemployment", "Industrial production", "Economic Sentiment Indicator", "HICP inflation", "ECB deposit rate"],
        sources="Eurostat, European Commission, ECB",
        scale=("Contraction", "Expansion"), asof=lambda r: (fmt_day(r["as_of"]) + " (" + fmt_month(r["data_month"]) + " data)") if r.get("data_month") else fmt_month(r["as_of"]) + " data",
    ),
    "crypto": dict(
        name="Crypto Signal", short="Crypto", kind="dial", freq="Daily",
        desc="Bitcoin and Ether trend, momentum, volatility and drawdown, scored against their own history since 2018.",
        inputs=["BTC vs 200-day average", "ETH vs 200-day average", "BTC 90-day return", "BTC 30-day volatility (inverted)",
                "BTC drawdown from 1-year high", "ETH/BTC 90-day change"],
        sources="Yahoo Finance daily prices (BTC-USD, ETH-USD)",
        scale=("Deep drawdown", "Strong"), asof=lambda r: "Close of " + fmt_day(r["as_of"]),
    ),
    "inflation": dict(
        name="Inflation Pressure Signal", short="Inflation Pressure", kind="chart", freq="Daily",
        desc="How fast prices are rising in the US and euro area compared with the past decade. Higher means more inflation pressure.",
        inputs=["US CPI-U 3-month change", "US core CPI 3-month change", "US core PCE 3-month change",
                "US 10-year breakeven inflation", "Euro area HICP 3-month change"],
        sources="BLS, BEA, Federal Reserve via FRED; Eurostat",
        scale=("Cool", "Hot"), asof=lambda r: (fmt_day(r["as_of"]) + " (" + fmt_month(r["data_month"]) + " data)") if r.get("data_month") else fmt_month(r["as_of"]) + " data",
    ),
    "labor": dict(
        name="US Labor Market Signal", short="US Labor Market", kind="chart", freq="Daily",
        desc="Unemployment, hiring and jobless claims combined into one reading of US labor-market strength.",
        inputs=["Unemployment rate", "Payrolls 3-month change", "Initial jobless claims", "Continued claims", "Unemployment 3-month change"],
        sources="BLS and US Department of Labor via FRED",
        scale=("Weak", "Strong"), asof=lambda r: (fmt_day(r["as_of"]) + " (" + fmt_month(r["data_month"]) + " data)") if r.get("data_month") else fmt_month(r["as_of"]) + " data",
    ),
    "financial_conditions": dict(
        name="Financial Conditions Signal", short="Financial Conditions", kind="chart", freq="Daily",
        desc="How easy or tight money and credit are: financial-conditions index, credit spreads, real yields, the yield curve and the Fed balance sheet.",
        inputs=["Chicago Fed NFCI (inverted)", "High-yield spread (inverted)", "Investment-grade spread (inverted)",
                "10-year real yield (inverted)", "10y–3m Treasury spread", "Fed balance sheet 1-year change"],
        sources="Federal Reserve and ICE BofA via FRED",
        scale=("Tight", "Easy"), asof=lambda r: fmt_day(r["as_of"]),
    ),
    "asia_market": dict(
        name="Asian Market Signal", short="Asian Market", kind="dial", freq="Daily",
        desc="Seven Asian stock indexes, each scored on its distance from its 200-day average and its 3-month change, combined into one 0–100 reading.",
        inputs=["Nikkei 225 trend and 3-month change", "Hang Seng trend and 3-month change", "Shanghai Composite trend and 3-month change",
                "KOSPI trend and 3-month change", "Taiwan Weighted trend and 3-month change", "Straits Times trend and 3-month change",
                "Sensex trend and 3-month change"],
        sources="Yahoo Finance daily closes (Nikkei 225 cross-checked with FRED)",
        scale=("Stressed", "Strong"), asof=lambda r: "Close of " + fmt_day(r["as_of"]),
    ),
    "fear_greed": dict(
        name="Fear and Greed Signal", short="Fear and Greed", kind="chart", freq="Daily",
        desc="Global Signal's own risk-appetite reading from volatility, stock trend and momentum, credit spreads and Bitcoin momentum. Low means fear, high means greed.",
        inputs=["VIX (inverted)", "S&P 500 vs 200-day average", "S&P 500 3-month change", "US high-yield spread (inverted)",
                "High-yield minus investment-grade spread (inverted)", "Bitcoin 90-day return"],
        sources="Cboe, S&P Dow Jones Indices and ICE BofA via FRED; Yahoo Finance (Bitcoin)",
        scale=("Fear", "Greed"), asof=lambda r: "Close of " + fmt_day(r["as_of"]),
    ),
    "dollar": dict(
        name="US Dollar Signal", short="US Dollar", kind="chart", freq="Daily",
        desc="The Fed's broad dollar index scored on its trend and its 3-month and 12-month changes. Higher means a stronger dollar.",
        inputs=["Broad dollar vs 200-day average", "Broad dollar 3-month change", "Broad dollar 12-month change"],
        sources="Federal Reserve H.10 via FRED",
        scale=("Weak", "Strong"), asof=lambda r: fmt_day(r["as_of"]),
    ),
}

ORDER = ["global_market", "us_economy", "euro_economy", "asia_market", "crypto", "fear_greed", "inflation", "labor", "financial_conditions", "dollar"]


def spark_svg(hist, w, h, color, fill=True, band=False, baseline=None):
    if len(hist) < 2:
        return ""
    ys = [v for _, v in hist]
    lo, hi = min(ys), max(ys)
    if baseline is not None:
        lo, hi = min(lo, baseline), max(hi, baseline)
    pad = (hi - lo) * 0.12 or 1
    lo, hi = lo - pad, hi + pad
    n = len(hist)
    pts = [(i / (n - 1) * w, h - (v - lo) / (hi - lo) * h) for i, v in enumerate(ys)]
    line = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    area = f"{line} L{w:.1f},{h:.1f} L0,{h:.1f} Z"
    gid = f"g{abs(hash((hist[0][0], color, w))) % 10**8}"
    out = [f'<svg class="spark" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">']
    if fill:
        out.append(f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{color}" stop-opacity="0.35"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>')
        out.append(f'<path d="{area}" fill="url(#{gid})"/>')
    if baseline is not None:
        yb = h - (baseline - lo) / (hi - lo) * h
        out.append(f'<line x1="0" x2="{w}" y1="{yb:.1f}" y2="{yb:.1f}" stroke="rgba(234,237,176,0.25)" stroke-dasharray="4 5" vector-effect="non-scaling-stroke"/>')
    out.append(f'<path d="{line}" fill="none" stroke="{color}" stroke-width="2.2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>')
    ex, ey = pts[-1]
    out.append("</svg>")
    dot = f'<span class="enddot" style="left:{ex / w * 100:.2f}%;top:{ey / h * 100:.2f}%;background:{color}"></span>'
    return f'<div class="sparkwrap">{"".join(out)}{dot}</div>'


TONE_COLOR = {"bad": "#FD7735", "weak": "#F2A65A", "mid": "#EAEDB0", "good": "#CCFF00"}


def gauge_svg(value, tone, size="lg"):
    import math
    color = TONE_COLOR[tone]
    cx, cy, r = 120, 118, 96
    def pt(v, rr):
        a = math.pi * (1 - v / 100)
        return cx + rr * math.cos(a), cy - rr * math.sin(a)
    def arc(v0, v1, rr):
        x0, y0 = pt(v0, rr)
        x1, y1 = pt(v1, rr)
        return f"M{x0:.2f},{y0:.2f} A{rr},{rr} 0 0 1 {x1:.2f},{y1:.2f}"
    ticks = []
    for v in range(0, 101, 5):
        xa, ya = pt(v, r + 12)
        xb, yb = pt(v, r + (20 if v % 25 == 0 else 16))
        ticks.append(f'<line x1="{xa:.1f}" y1="{ya:.1f}" x2="{xb:.1f}" y2="{yb:.1f}" stroke="rgba(234,237,176,{0.45 if v % 25 == 0 else 0.2})" stroke-width="{1.6 if v % 25 == 0 else 1}"/>')
    labels = []
    for v in (0, 25, 50, 75, 100):
        x, y = pt(v, r + 32)
        labels.append(f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" class="gtick">{v}</text>')
    nx, ny = pt(value, r - 16)
    gid = f"gg{int(value*10)}{size}"
    return f'''<svg class="gauge {size}" viewBox="0 0 240 132" role="img" aria-label="Reading {value:.1f} out of 100">
<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{color}" stop-opacity="0.55"/><stop offset="1" stop-color="{color}"/></linearGradient>
<filter id="glow{gid}" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="3.5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>
<path d="{arc(0, 100, r)}" stroke="rgba(234,237,176,0.10)" stroke-width="14" fill="none" stroke-linecap="round"/>
<path d="{arc(0, 40, r)}" stroke="rgba(253,119,53,0.22)" stroke-width="14" fill="none"/>
<path d="{arc(60, 100, r)}" stroke="rgba(204,255,0,0.16)" stroke-width="14" fill="none"/>
{''.join(ticks)}{''.join(labels)}
<path d="{arc(0, max(value, 0.6), r)}" stroke="url(#{gid})" stroke-width="14" fill="none" stroke-linecap="round" filter="url(#glow{gid})"/>
<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#F4F6D8" stroke-width="2.4" stroke-linecap="round"/>
<circle cx="{cx}" cy="{cy}" r="6" fill="#0d1412" stroke="#F4F6D8" stroke-width="2"/>
</svg>'''


def change_html(r):
    c = r.get("change_1m")
    if c is None:
        return ""
    arrow = "▲" if c > 0 else ("▼" if c < 0 else "•")
    cls = "up" if c > 0 else ("down" if c < 0 else "")
    return f'<span class="chg {cls}">{arrow} {abs(c):.1f}</span><span class="chglbl">vs 1 month ago</span>'


def comp_bars(r):
    rows = []
    for c in r["components"]:
        if c["z"] is None:
            rows.append(f'<li class="na"><span class="cl">{c["label"]}</span><span class="cv">not in this month</span></li>')
            continue
        z = c["z"]
        w = min(abs(z), 2.5) / 2.5 * 50
        side = "pos" if z >= 0 else "neg"
        style = f"left:50%;width:{w:.1f}%" if z >= 0 else f"right:50%;width:{w:.1f}%"
        rows.append(f'<li><span class="cl">{c["label"]}</span><span class="bar"><i class="{side}" style="{style}"></i></span><span class="cv">{z:+.2f}</span></li>')
    return '<ul class="comps">' + "".join(rows) + "</ul>"


def hero_card(key):
    r, m = S[key], META[key]
    tone = TONE[r["regime"]]
    return f'''<article class="card hero tone-{tone}">
  <div class="chead"><span class="freq">{m["freq"]}</span><h2>{m["name"]}</h2></div>
  <div class="gaugewrap">{gauge_svg(r["value"], tone)}
    <div class="gval"><span class="num">{r["value"]:.1f}</span><span class="den">/ 100</span></div>
  <div class="regime"><span class="pill">{r["regime"]}</span>{change_html(r)}</div>
  <div class="scale"><span>{m["scale"][0]}</span><span>50 = typical</span><span>{m["scale"][1]}</span></div>
  <p class="desc">{m["desc"]}</p>
  {spark_svg(r["history"][-260:] if m["freq"] == "Daily" else r["history"][-60:], 400, 64, TONE_COLOR[tone], baseline=50)}
  <div class="meta"><span>As of {m["asof"](r)}</span><span>{r["n_components"]} of {len(r["components"])} inputs</span></div>
  <details><summary>What goes in</summary>{comp_bars(r)}<p class="src">Sources: {m["sources"]}</p></details>
</article>'''


def small_card(key):
    r, m = S[key], META[key]
    tone = TONE[r["regime"]]
    if m["kind"] == "dial":
        visual = f'''<div class="gaugewrap small">{gauge_svg(r["value"], tone, "sm")}
      <div class="gval"><span class="num">{r["value"]:.1f}</span><span class="den">/ 100</span></div></div>
    <div class="regime"><span class="pill">{r["regime"]}</span>{change_html(r)}</div>
    <div class="scale"><span>{m["scale"][0]}</span><span>50 = typical</span><span>{m["scale"][1]}</span></div>'''
        chart = spark_svg(r["history"][-260:], 400, 56, TONE_COLOR[tone], baseline=50)
    else:
        visual = f'''<div class="bigrow"><div class="bignum tone-{tone}">{r["value"]:.1f}<span class="den">/ 100</span></div><span class="pill">{r["regime"]}</span></div>
    <div class="chgline left">{change_html(r)}</div>'''
        hist = r["history"][-520:] if m["freq"] == "Daily" else r["history"][-60:]
        chart = f'<div class="chartblock">{spark_svg(hist, 400, 110, TONE_COLOR[tone], baseline=50)}<div class="xlab"><span>{fmt_day(hist[0][0]) if m["freq"]=="Daily" else fmt_month(hist[0][0])}</span><span>dashed = 50</span><span>{fmt_day(hist[-1][0]) if m["freq"]=="Daily" else fmt_month(hist[-1][0])}</span></div></div>'
        chart += f'<div class="scale"><span>{m["scale"][0]}</span><span>50 = typical</span><span>{m["scale"][1]}</span></div>'
    return f'''<article class="card small tone-{tone}">
  <div class="chead"><span class="freq">{m["freq"]}</span><h3>{m["name"]}</h3></div>
  {visual}
  <p class="desc">{m["desc"]}</p>
  {chart}
  <div class="meta"><span>As of {m["asof"](r)}</span><span>{r["n_components"]} of {len(r["components"])} inputs</span></div>
  <details><summary>What goes in</summary>{comp_bars(r)}<p class="src">Sources: {m["sources"]}</p></details>
</article>'''


retrieved = datetime.fromisoformat(FETCH["retrieved_at"]).astimezone(ZoneInfo("America/Los_Angeles"))
def fmt_ts(dt):
    return f"{MONTHS[dt.month-1]} {dt.day}, {dt.year}, {dt.strftime('%-I:%M %p')} PT"

built = fmt_ts(retrieved)
session = META_C.get("last_complete_us_session")
session_txt = fmt_day(session) if session else "the latest close"
if REFRESH:
    changed = REFRESH.get("changed", [])
    names = {k: META[k]["short"] for k in META}
    if REFRESH.get("first_run"):
        change_txt = "First logged daily refresh"
    elif changed:
        change_txt = "Changed since previous refresh: " + ", ".join(names[k] for k in changed)
    else:
        change_txt = "No signal changed since the previous refresh"
else:
    change_txt = ""

html = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Global Signal | Signals</title>
<meta name="robots" content="index,follow">
<link rel="canonical" href="https://www.globalsignal.org/signals/">
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32x32.png">
<link rel="icon" type="image/png" sizes="16x16" href="/favicon-16x16.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;700&family=Source+Serif+4:opsz,wght@8..60,500;8..60,600&display=swap" rel="stylesheet">
<style>
:root{{--void:#0a0f0e;--deep:#0d1412;--emerald:#182825;--terminal:#1a2e2a;--neon:#CCFF00;--champ:#EAEDB0;--copper:#FD7735;
--text:#d4d7a8;--text2:#a8ab85;--muted:#8d9070;--border:rgba(234,237,176,0.10);--mono:'JetBrains Mono',monospace;--sans:'Inter',sans-serif;--serif:'Source Serif 4',Georgia,serif;}}
*{{box-sizing:border-box}}
html,body{{margin:0;background:var(--void);color:var(--text);font-family:var(--sans);-webkit-font-smoothing:antialiased}}
body{{background-image:linear-gradient(rgba(234,237,176,0.035) 1px,transparent 1px),linear-gradient(90deg,rgba(234,237,176,0.035) 1px,transparent 1px),radial-gradient(1200px 600px at 50% -100px,rgba(47,89,81,0.55),transparent 70%);background-size:48px 48px,48px 48px,auto;}}
a{{color:var(--neon);text-decoration:none}}
.wrap{{max-width:1320px;margin:0 auto;padding:0 40px}}
header.top{{border-bottom:1px solid var(--border);background:rgba(10,15,14,0.75);backdrop-filter:blur(8px)}}
.nav{{display:flex;align-items:center;justify-content:space-between;height:84px;gap:12px}}
.nav img{{height:46px;width:auto;display:block}}
.nav nav{{display:flex;gap:30px;font-family:var(--mono);font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--text2)}}
.nav nav .active{{color:var(--neon)}}
.nav nav a{{color:inherit;text-decoration:none}}
.nav nav a:hover{{color:var(--neon)}}
.hero-head{{padding:54px 0 30px;display:grid;grid-template-columns:1.25fr 1fr;gap:40px;align-items:end}}
.kicker{{font-family:var(--mono);font-size:12px;letter-spacing:.22em;text-transform:uppercase;color:var(--neon);margin:0 0 14px}}
h1{{font-family:var(--serif);font-weight:600;font-size:56px;line-height:1.04;margin:0 0 16px;color:#f1f3cf;letter-spacing:-.01em}}
h1 em{{font-style:normal;color:var(--neon)}}
.lede{{font-size:18px;line-height:1.55;color:var(--text2);margin:0;max-width:640px}}
.built{{justify-self:end;text-align:right;font-family:var(--mono);font-size:12px;color:var(--muted);line-height:1.8}}
.built b{{color:var(--champ);font-weight:500}}
.refreshdot{{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--neon);margin-right:7px;vertical-align:1px;box-shadow:0 0 8px rgba(204,255,0,.7)}}
.section-label{{display:flex;align-items:center;gap:14px;margin:26px 0 18px;font-family:var(--mono);font-size:12px;letter-spacing:.2em;text-transform:uppercase;color:var(--text2)}}
.section-label::after{{content:"";flex:1;height:1px;background:var(--border)}}
.grid3{{display:grid;grid-template-columns:repeat(3,1fr);gap:22px}}
.grid5{{display:grid;grid-template-columns:repeat(6,1fr);gap:22px}}
.grid5 .card:nth-child(1),.grid5 .card:nth-child(2),.grid5 .card:nth-child(3){{grid-column:span 2}}
.grid5 .card:nth-child(n+4){{grid-column:span 3}}
.card{{position:relative;border:1px solid var(--border);border-radius:18px;padding:24px 24px 20px;background:linear-gradient(180deg,rgba(26,46,42,0.85),rgba(13,20,18,0.92));box-shadow:0 10px 40px rgba(0,0,0,.35),inset 0 1px 0 rgba(234,237,176,.06);overflow:hidden}}
.card::before{{content:"";position:absolute;inset:0 0 auto 0;height:3px;background:var(--tone);opacity:.9}}
.card::after{{content:"";position:absolute;width:340px;height:340px;border-radius:50%;right:-140px;top:-180px;background:radial-gradient(circle,var(--tone) 0%,transparent 65%);opacity:.10;pointer-events:none}}
.tone-bad{{--tone:#FD7735}} .tone-weak{{--tone:#F2A65A}} .tone-mid{{--tone:#EAEDB0}} .tone-good{{--tone:#CCFF00}}
.chead{{display:flex;flex-direction:column;gap:6px;margin-bottom:6px}}
.freq{{font-family:var(--mono);font-size:11px;letter-spacing:.18em;text-transform:uppercase;color:var(--muted)}}
h2{{margin:0;font-size:24px;font-weight:600;color:#f1f3cf;letter-spacing:-.01em}}
h3{{margin:0;font-size:20px;font-weight:600;color:#f1f3cf}}
.gaugewrap{{margin:6px auto 0;max-width:360px}}
.gauge{{width:100%;height:auto;display:block}}
.gtick{{font-family:var(--mono);font-size:10px;fill:rgba(212,215,168,.55)}}
.gval{{text-align:center;margin-top:4px;white-space:nowrap}}
.gval .num{{font-family:var(--mono);font-weight:700;font-size:52px;color:#f6f8dc;letter-spacing:-.03em}}
.gaugewrap.small{{max-width:270px}}
.gaugewrap.small .gval .num{{font-size:40px}}
.den{{font-family:var(--mono);font-size:14px;color:var(--muted);margin-left:4px;white-space:nowrap}}
.regime{{display:flex;align-items:center;justify-content:center;gap:12px;margin-top:10px;flex-wrap:wrap}}
.pill{{display:inline-block;white-space:nowrap;font-family:var(--mono);font-size:13px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--tone);border:1px solid var(--tone);padding:6px 12px;border-radius:999px;background:rgba(0,0,0,.25)}}
.chg{{font-family:var(--mono);font-size:13px;color:var(--text2)}}
.chg.up{{color:#CCFF00}} .chg.down{{color:#FD7735}}
.chglbl{{font-family:var(--mono);font-size:11px;color:var(--muted);margin-left:-6px}}
.scale{{display:flex;justify-content:space-between;font-family:var(--mono);font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:12px 0 0}}
.desc{{font-size:14.5px;line-height:1.5;color:var(--text2);margin:14px 0 12px}}
.sparkwrap{{position:relative;width:100%}}
.spark{{display:block;width:100%;height:64px}}
.card.small .spark{{height:56px}}
.chartblock .spark{{height:120px}}
.enddot{{position:absolute;width:9px;height:9px;border-radius:50%;transform:translate(-50%,-50%);box-shadow:0 0 0 3px rgba(10,15,14,.9),0 0 12px currentColor}}
.xlab{{display:flex;justify-content:space-between;font-family:var(--mono);font-size:10.5px;color:var(--muted);margin-top:6px}}
.meta{{display:flex;justify-content:space-between;gap:10px;font-family:var(--mono);font-size:11.5px;color:var(--text2);margin-top:12px;padding-top:12px;border-top:1px solid var(--border)}}
details{{margin-top:10px}}
summary{{cursor:pointer;font-family:var(--mono);font-size:11.5px;letter-spacing:.1em;text-transform:uppercase;color:var(--champ);list-style:none}}
summary::-webkit-details-marker{{display:none}}
summary::before{{content:"+ ";color:var(--neon)}}
details[open] summary::before{{content:"– "}}
.comps{{list-style:none;margin:10px 0 0;padding:0;display:flex;flex-direction:column;gap:6px}}
.comps li{{display:grid;grid-template-columns:1fr 90px 46px;gap:10px;align-items:center;font-size:12px;color:var(--text2)}}
.bar{{position:relative;height:6px;background:rgba(234,237,176,.08);border-radius:3px}}
.bar::before{{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:1px;background:rgba(234,237,176,.35)}}
.bar i{{position:absolute;top:0;bottom:0;border-radius:3px}}
.bar i.pos{{background:#CCFF00}} .bar i.neg{{background:#FD7735}}
.cv{{font-family:var(--mono);font-size:11.5px;text-align:right;color:var(--champ)}}
.comps li.na{{grid-template-columns:1fr auto}} .comps li.na .cv{{color:var(--muted)}}
.src{{font-family:var(--mono);font-size:11px;color:var(--muted);margin:10px 0 0}}
.bigrow{{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:10px}}
.bignum{{font-family:var(--mono);font-weight:700;font-size:64px;line-height:1;color:#f6f8dc;letter-spacing:-.04em;white-space:nowrap}}
.bignum .den{{font-size:16px;letter-spacing:0}}
.bigside{{display:flex;flex-direction:column;align-items:flex-end;gap:8px;padding-bottom:6px;margin-left:auto}}
.chgline{{display:flex;gap:8px;align-items:center;white-space:nowrap}}\n.chgline.left{{margin-top:10px}}
.method{{margin:56px 0 0;display:grid;grid-template-columns:1.2fr 1fr;gap:28px}}
.panel{{border:1px solid var(--border);border-radius:18px;padding:28px 30px;background:rgba(13,20,18,.75)}}
.panel h2{{font-family:var(--serif);font-size:28px;margin:0 0 14px}}
.panel p, .panel li{{font-size:14.5px;line-height:1.6;color:var(--text2)}}
.panel ol{{padding-left:20px;margin:0}}
.panel li{{margin-bottom:6px}}
.legend{{display:flex;gap:18px;flex-wrap:wrap;margin-top:14px;font-family:var(--mono);font-size:12px;color:var(--text2)}}
.legend i{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:-1px}}
footer{{margin-top:48px;border-top:1px solid var(--border);padding:26px 0 40px;color:var(--muted);font-size:12.5px;line-height:1.6}}
footer .fine{{max-width:980px}}
@media (max-width: 1100px){{ .grid3{{grid-template-columns:1fr}} .grid5{{grid-template-columns:repeat(2,1fr)}} .grid5 .card{{grid-column:span 1 !important}} .grid5 .card:last-child{{grid-column:span 2 !important}} .hero-head,.method{{grid-template-columns:1fr}} .built{{justify-self:start;text-align:left}} }}
@media (max-width: 640px){{
 .wrap{{padding:0 18px}} .nav{{height:68px}} .nav img{{height:34px}} .nav nav{{display:none}} .nav img{{height:32px}}
 .hero-head{{padding:32px 0 18px;gap:18px}} h1{{font-size:38px}} .lede{{font-size:16px}}
 .grid3,.grid5{{grid-template-columns:1fr;gap:16px}}
 .grid5 .card:last-child{{grid-column:span 1 !important}}
 .card{{padding:20px 18px 18px;border-radius:16px}}
 h2{{font-size:22px}} .gval .num{{font-size:46px}} .bignum{{font-size:54px}}
 .pill{{font-size:12px;padding:6px 10px;letter-spacing:.08em}}
 .comps li{{grid-template-columns:1fr 64px 44px}}
}}
</style>
</head>
<body>
<header class="top"><div class="wrap nav">
  <a href="https://www.globalsignal.org/" aria-label="Global Signal Home"><img src="/signals/assets/primary-logo-neon.png" alt="Global Signal"></a>
  <nav><a href="https://www.globalsignal.org/#featured">Videos</a><span class="active">Signals</span><a href="https://www.globalsignal.org/newsletter">Newsletter</a><a href="https://www.globalsignal.org/methodology">Methodology</a></nav>
</div></header>
<main class="wrap">
  <section class="hero-head">
    <div>
      <p class="kicker">Global Signal · Signals</p>
      <h1>Global Signal <em>Index</em></h1>
    </div>
    <div class="built"><span class="refreshdot"></span>Last refreshed <b>{built}</b><br>Refreshes daily · all ten signals recomputed<br>Market signals through the {session_txt} close<br>Monthly signals use the latest published month{('<br>' + change_txt) if change_txt else ''}</div>
  </section>

  <div class="section-label">Top signals</div>
  <section class="grid3">
    {hero_card("global_market")}
    {hero_card("us_economy")}
    {hero_card("euro_economy")}
  </section>

  <div class="section-label">More signals</div>
  <section class="grid5">
    {small_card("asia_market")}
    {small_card("crypto")}
    {small_card("fear_greed")}
    {small_card("inflation")}
    {small_card("labor")}
    {small_card("financial_conditions")}
    {small_card("dollar")}
  </section>

</main>
<footer><div class="wrap"><p class="fine">General commentary on public data. Not investment advice and not a recommendation to buy or sell any security. Global Signal is not a registered investment adviser. Official data are revised, and past readings do not predict future outcomes. © 2026 Global Signal</p></div></footer>
<script>if(location.search.includes('open'))document.querySelectorAll('details').forEach(d=>d.open=true);</script>
</body>
</html>'''

(ROOT / "index.html").write_text(html)
print("wrote", ROOT / "index.html", len(html))

HOME = ROOT.parent / "index.html"
HOME_START = "<!-- signals-home:start -->"
HOME_END = "<!-- signals-home:end -->"
HOME_KEYS = ["global_market", "us_economy", "euro_economy"]


def home_card(key):
    r, m = S[key], META[key]
    tone = TONE[r["regime"]]
    return f'''<article class="home-signal-card tone-{tone}">
                    <p class="home-signal-freq">{m["freq"]}</p>
                    <h3>{m["name"]}</h3>
                    <div class="home-signal-gauge">{gauge_svg(r["value"], tone)}</div>
                    <div class="home-signal-value"><span class="num">{r["value"]:.1f}</span><span class="den">/ 100</span></div>
                    <p class="home-signal-regime"><span class="pill">{r["regime"]}</span></p>
                    <p class="home-signal-asof">As of {m["asof"](r)}</p>
                </article>'''


def write_homepage():
    home = HOME.read_text()
    if HOME_START not in home or HOME_END not in home:
        raise SystemExit("homepage is missing signals-home markers")
    cards = "\n".join(home_card(key) for key in HOME_KEYS)
    block = f'''                <div class="home-signals-head">
                    <h2 class="section-title" id="home-signals-heading">Global Signal Index</h2>
                    <a class="home-signals-more" href="/signals/">See more</a>
                </div>
                <div class="home-signals-grid">
                {cards}
                </div>
'''
    before, rest = home.split(HOME_START, 1)
    _, after = rest.split(HOME_END, 1)
    HOME.write_text(before + HOME_START + "\n" + block + "                " + HOME_END + after)
    print("wrote", HOME, "homepage signals")


write_homepage()
