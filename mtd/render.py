"""Build the dashboard web page (docs/index.html) and the morning email body."""
import html
import math
import datetime as dt

import pandas as pd

BG, CARD, LINE, TXT, MUTED = "#0E1525", "#18223A", "#2E3B57", "#E9EDF4", "#9AA5B8"
CALM, WARM, HOT, GOOD = "#34435F", "#EFAF5F", "#D4532F", "#3FA37A"
TXT_ON = {CALM: "#E9EDF4", WARM: "#14213D", HOT: "#FFFFFF", GOOD: "#FFFFFF", "#26324B": "#B3BDCE"}
FONT = "Inter,Segoe UI,Roboto,Helvetica,Arial,sans-serif"


def _band(v, lo, hi, reverse=False):
    """Calm / warm / hot for a value with two cut-offs (reverse: smaller is hotter)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "#26324B"
    if reverse:
        return HOT if v < lo else WARM if v <= hi else CALM
    return HOT if v >= hi else WARM if v >= lo else CALM


def signs(r: pd.Series, cfg: dict):
    """The ten poster signs: (no, name, value text, colour, kind, hint)."""
    months = r["days_since_washout"] / 30.4 if pd.notna(r["days_since_washout"]) else float("nan")
    gap = (r["ema5"] / r["ema10"] - 1) * 100
    ema_col = HOT if gap < 0 else (WARM if gap < 0.3 else CALM)
    ema_txt = "Below" if gap < 0 else ("Close" if gap < 0.3 else "Above")
    div = (r["breadth_peak60"] - r["breadth"]) * 100
    below_high = -r["pct_from_60d_high"] * 100
    return [
        (1, "Big run up", f"{r['run125']*100:.0f}%", _band(r["run125"] * 100, 15, 25), "score", "rise from 6-month low"),
        (2, "Late in the cycle", "no washout" if math.isnan(months) else f"{months:.1f} mo", HOT if math.isnan(months) else _band(months, 2, 4), "score", "since breadth was below 15%"),
        (3, "Price sluggish", f"{r['range15']*100:.1f}%", _band(r["range15"] * 100, 5, 8, reverse=True), "score", "15-day high–low range"),
        (4, "Far above 50 EMA", f"{r['vs50']*100:+.1f}%", _band(r["vs50"] * 100, 4, 7), "caution", "index vs its 50 EMA"),
        (5, "Churn days", f"{int(r['churn_days20'])}", _band(r["churn_days20"], 2, 3), "score", "in last 20 sessions"),
        (6, "Breadth divergence", f"{div:.0f} pts", _band(div, 10, 25), "score", f"breadth {r['breadth']*100:.0f}% vs peak {r['breadth_peak60']*100:.0f}%"),
        (7, "Sellers wake up", f"{r['rpp5']:.2f}", _band(r["rpp5"], 0.30, 0.45), "score", "reverse pivots / stock, 5 days"),
        (8, "5 vs 10 EMA", ema_txt, ema_col, "caution", f"gap {gap:+.2f}%"),
        (9, "Close to the high", f"{below_high:.1f}% below", _band(below_high, 2, 5, reverse=True), "gate", "60-session high · must be true"),
        (10, "My last 3 trades", "your call", "#26324B", "caution", "check your own book"),
    ]


AUDIT_COLS = [  # (column in signals frame, header, format)
    ("close", "Index close", "{:,.2f}"),
    ("n_stocks", "Stocks", "{:,.0f}"),
    ("n_mom", "Above 21 EMA", "{:,.0f}"),
    ("breadth", "Breadth %", "{:.1%}"),
    ("pp", "PP", "{:,.0f}"),
    ("rpp", "Rev PP", "{:,.0f}"),
    ("pp5", "PP 5d / stock", "{:.3f}"),
    ("rpp5", "Rev PP 5d / stock", "{:.3f}"),
    ("vol_vs50", "Volume vs 50d", "{:.2f}"),
    ("vs21", "Index vs 21 EMA", "{:+.2%}"),
    ("vs50", "Index vs 50 EMA", "{:+.2%}"),
    ("top_score", "Top score", "{:.0f}"),
    ("bottom_score", "Bottom score", "{:.0f}"),
    ("exit_rule", "Exit rule", None),
    ("status", "Status", None),
    ("source", "Source", None),
]


def audit_frame(S: pd.DataFrame, days: int = 90) -> pd.DataFrame:
    A = S[S["breadth"].notna()].tail(days).copy()
    return A[[c for c, _, _ in AUDIT_COLS]].iloc[::-1]


def audit_table(S: pd.DataFrame, days: int = 90) -> str:
    A = audit_frame(S, days)
    head = "".join(f"<th>{h}</th>" for _, h, _ in AUDIT_COLS)
    rows = []
    for d, r in A.iterrows():
        cells = []
        for c, _, f in AUDIT_COLS:
            v = r[c]
            if c == "exit_rule":
                t = "ON" if v else ""
            elif f is None:
                t = "" if (v is None or (isinstance(v, float) and math.isnan(v))) else str(v)
            else:
                t = "" if pd.isna(v) else f.format(v)
            cells.append(f"<td>{html.escape(t)}</td>")
        rows.append(f"<tr><td>{d:%d %b %Y}</td>{''.join(cells)}</tr>")
    return f'<div class="audit"><table><tr><th>Date</th>{head}</tr>{"".join(rows)}</table></div>'


def bottom_signs(r: pd.Series):
    return [
        ("Washout", r["B1_washout"], "breadth <15% in last 10 days"),
        ("Capitulation", r["B2_capitulation"], "reverse pivots >0.80 in 10 days"),
        ("Oversold", r["B3_oversold"], ">5% below 21 EMA in 10 days"),
        ("Depth", r["B4_depth"], ">10% below 125-day high"),
        ("Panic volume", r["B5_panic"], "1.3× volume on a −1.5% day"),
        ("Sellers fading", r["B6_fading"], "reverse pivots <70% of 10-day peak"),
    ]


def _status_colour(s):
    return {"TOP ZONE": HOT, "EXIT RULE ON": HOT, "BOTTOM ZONE": GOOD, "BUY CONFIRMED": GOOD}.get(s, CALM)


def _spark(x, y, w, h, colour, y_lines=(), fill_zones=None, ymin=None, ymax=None, step=False):
    """Simple inline SVG line chart."""
    y = [float(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else None for v in y]
    vals = [v for v in y if v is not None]
    lo = ymin if ymin is not None else min(vals)
    hi = ymax if ymax is not None else max(vals)
    if hi == lo:
        hi = lo + 1
    n = len(y)
    X = lambda i: 4 + (w - 8) * i / max(n - 1, 1)
    Y = lambda v: 4 + (h - 8) * (1 - (v - lo) / (hi - lo))
    parts = []
    if fill_zones is not None:
        for i, z in enumerate(fill_zones):
            if z:
                parts.append(f'<rect x="{X(i)-(w-8)/n/2:.1f}" y="0" width="{(w-8)/n+0.6:.1f}" height="{h}" fill="{z}" opacity="0.28"/>')
    for v, c in y_lines:
        parts.append(f'<line x1="4" x2="{w-4}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{c}" stroke-dasharray="4 4" stroke-width="1"/>')
    pts, path = [], ""
    for i, v in enumerate(y):
        if v is None:
            continue
        if step and pts:
            pts.append(f"{X(i):.1f},{float(pts[-1].split(',')[1]):.1f}")
        pts.append(f"{X(i):.1f},{Y(v):.1f}")
    path = " ".join(pts)
    parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="1.8"/>')
    return f'<svg viewBox="0 0 {w} {h}" width="100%" preserveAspectRatio="none" role="img" aria-label="chart">{"".join(parts)}</svg>'


def page(S: pd.DataFrame, cfg: dict, meta: dict) -> str:
    S = S[S["breadth"].notna()]
    r = S.iloc[-1]
    prev = S.iloc[-2]
    asof = S.index[-1].strftime("%a %d %b %Y")
    status = r["status"] or "NO SIGNAL"
    chg = (r["close"] / prev["close"] - 1) * 100
    tz, bz = cfg["top"]["zone_score"], cfg["bottom"]["zone_score"]
    top_col = HOT if r["top_score"] >= tz else (WARM if r["top_score"] == tz - 1 else CALM)
    bot_col = GOOD if r["bottom_score"] >= bz else (WARM if r["bottom_score"] == bz - 1 else CALM)
    last_cross = S.index[S["ema_cross"] != 0]
    cross_txt = f"since {last_cross[-1]:%d %b}" if len(last_cross) else ""
    washout = r["last_washout"]
    wash_txt = f"{washout:%d %b %Y}" if pd.notna(washout) else "none on record"

    def tile(label, value, colour, sub=""):
        return (f'<div class="tile"><div class="lab">{label}</div>'
                f'<div class="val" style="background:{colour};color:{TXT_ON.get(colour, TXT)}">{value}</div>'
                f'<div class="sub">{sub}</div></div>')

    tiles = "".join([
        tile("Status", status, _status_colour(r["status"])),
        tile("Top score", f"{int(r['top_score'])} / 6", top_col, "counts only near the high" if not r["near_high"] else f"zone at {tz}+"),
        tile("Bottom score", f"{int(r['bottom_score'])} / 6", bot_col, f"zone at {bz}+"),
        tile("Exit rule", "ON" if r["exit_rule"] else "off", HOT if r["exit_rule"] else CALM, "breadth <30% and sellers > buyers"),
        tile("5 vs 10 EMA", "Above" if r["ema5_above_10"] else "Below", CALM if r["ema5_above_10"] else HOT, cross_txt),
    ])

    cards = []
    for no, name, val, col, kind, hint in signs(r, cfg):
        border = {"score": f"1.5px solid {TXT}", "gate": "1.5px solid transparent", "caution": f"1.5px dashed {TXT}"}[kind]
        cards.append(f'<div class="card" style="border:{border}"><div class="ct"><span class="no">{no}</span>{html.escape(name)}</div>'
                     f'<div class="cv" style="background:{col};color:{TXT_ON.get(col, TXT)}">{html.escape(val)}</div>'
                     f'<div class="sub">{html.escape(hint)}</div></div>')
    bots = "".join(f'<div class="bchip" style="background:{GOOD if on else CALM};color:{"#fff" if on else TXT}">'
                   f'<b>{html.escape(n)}</b><span>{html.escape(h)}</span></div>' for n, on, h in bottom_signs(r))

    N = cfg.get("history_days_on_charts", 250)
    C = S.iloc[-N:]
    zones = [HOT if t >= tz and nh else (GOOD if b >= bz else None) for t, b, nh in zip(C["top_score"], C["bottom_score"], C["near_high"])]
    ch_index = _spark(C.index, C["close"], 1000, 190, TXT, fill_zones=zones)
    ch_breadth = _spark(C.index, C["breadth"] * 100, 1000, 120, WARM, y_lines=[(15, GOOD), (30, HOT)], ymin=0, ymax=100)
    ch_top = _spark(C.index, C["top_score"], 1000, 80, HOT, y_lines=[(tz, HOT)], ymin=0, ymax=6, step=True)
    ch_bot = _spark(C.index, C["bottom_score"], 1000, 80, GOOD, y_lines=[(bz, GOOD)], ymin=0, ymax=6, step=True)
    d0, d1 = C.index[0].strftime("%d %b %Y"), C.index[-1].strftime("%d %b %Y")

    changes = S[(S["status"] != S["status"].shift(1)) & (S["status"] != "")].tail(12).iloc[::-1]
    log = "".join(f'<tr><td>{d:%d %b %Y}</td><td><span class="pill" style="background:{_status_colour(s)};color:{TXT_ON.get(_status_colour(s), TXT)}">{s}</span></td>'
                  f'<td>{c:,.0f}</td></tr>' for d, s, c in zip(changes.index, changes["status"], changes["close"]))

    v = meta.get("validation")
    val_txt = ""
    if v:
        val_txt = (f"<br><b>Check against your Excel macro</b> ({v['days']} overlapping days): breadth differs by {v['breadth_pts']:.1f} pts on average, "
                   f"stock count by {v['n_stocks_pct']:.1f}%.")
        if "sig_days" in v:
            val_txt += (f" Signals on {v['sig_days']} days: top score same on {v['top_match']:.0f}%, bottom score {v['bottom_match']:.0f}%, "
                        f"exit rule {v['exit_match']:.0f}%, status {v['status_match']:.0f}%.")
    stale = meta.get("stale")
    stale_html = f'<div class="warn">{html.escape(stale)}</div>' if stale else ""

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Market Top &amp; Bottom Dashboard</title>
<style>
body{{margin:0;background:{BG};color:{TXT};font-family:{FONT}}}
.wrap{{max-width:1180px;margin:0 auto;padding:28px 20px 40px}}
h1{{font-size:28px;margin:0 0 4px;letter-spacing:-.3px}} h2{{font-size:17px;margin:28px 0 10px;color:{TXT}}}
.meta{{color:{MUTED};font-size:14px}} .warn{{background:{HOT};color:#fff;padding:10px 14px;border-radius:8px;margin:14px 0;font-size:14px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:18px}}
.tile{{background:{CARD};border-radius:12px;padding:14px}} .lab{{font-size:12px;color:{MUTED};text-transform:uppercase;letter-spacing:.7px;font-weight:600}}
.val{{font-size:22px;font-weight:700;border-radius:8px;padding:8px 10px;margin:8px 0 6px;text-align:center}}
.sub{{font-size:12.5px;color:{MUTED};line-height:1.35}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}}
.card{{background:{CARD};border-radius:12px;padding:13px;display:flex;flex-direction:column;gap:8px}}
.ct{{font-weight:600;font-size:15px;display:flex;align-items:center;gap:8px}}
.no{{display:inline-flex;width:24px;height:24px;border-radius:12px;background:{TXT};color:{BG};font-size:12px;align-items:center;justify-content:center;flex-shrink:0}}
.cv{{font-size:17px;font-weight:700;border-radius:6px;padding:7px;text-align:center}}
.bots{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}}
.bchip{{border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:3px;font-size:14px}} .bchip span{{font-size:12px;opacity:.85}}
.chart{{background:{CARD};border-radius:12px;padding:12px 14px;margin-bottom:12px}} .chart .lab{{margin-bottom:6px}}
.axis{{display:flex;justify-content:space-between;font-size:12px;color:{MUTED};margin-top:4px}}
table{{width:100%;border-collapse:collapse;background:{CARD};border-radius:12px;overflow:hidden;font-size:14px}}
td{{padding:9px 12px;border-bottom:1px solid {LINE}}} .pill{{padding:3px 9px;border-radius:5px;font-weight:600;font-size:12.5px}}
.foot{{color:{MUTED};font-size:12.5px;margin-top:26px;line-height:1.5}}
.audit{{overflow:auto;max-height:620px;border-radius:12px}} .audit table{{font-size:12.5px;white-space:nowrap}}
.audit th{{position:sticky;top:0;background:{LINE};text-align:right;padding:8px 10px;font-weight:600}} .audit td{{text-align:right;padding:6px 10px}}
.audit th:first-child,.audit td:first-child{{text-align:left;position:sticky;left:0;background:{CARD}}} .audit th:first-child{{background:{LINE};z-index:2}}
a.dl{{color:{WARM}}}
.legend span{{display:inline-block;padding:2px 9px;border-radius:4px;margin-right:4px;font-size:12px;font-weight:600}}
</style></head><body><div class="wrap">
<h1>Market Top &amp; Bottom Dashboard</h1>
<div class="meta">{html.escape(cfg['index_name'])} · as of {asof} · close {r['close']:,.0f} ({chg:+.2f}%) · breadth {r['breadth']*100:.0f}% · last washout {wash_txt}</div>
{stale_html}
<div class="tiles">{tiles}</div>
<h2>Top signs <span class="legend" style="margin-left:10px"><span style="background:{CALM}">Calm</span><span style="background:{WARM};color:#14213D">Warming</span><span style="background:{HOT}">Near the top</span></span></h2>
<div class="cards">{''.join(cards)}</div>
<div class="sub" style="margin-top:8px">Solid border = counts in the top score (1, 2, 3, 5, 6, 7) · no border = must be true (9) · dashed = caution / context, not counted.</div>
<h2>Bottom signs <span class="sub">(green = on)</span></h2>
<div class="bots">{bots}</div>
<h2>Last {len(C)} sessions</h2>
<div class="chart"><div class="lab">Index · red = top zone, green = bottom zone</div>{ch_index}<div class="axis"><span>{d0}</span><span>{d1}</span></div></div>
<div class="chart"><div class="lab">Breadth: % of stocks above 21 EMA · lines at 15% (washout) and 30% (exit)</div>{ch_breadth}</div>
<div class="chart"><div class="lab">Top score (0–6)</div>{ch_top}</div>
<div class="chart"><div class="lab">Bottom score (0–6)</div>{ch_bot}</div>
<h2>Recent signal changes</h2>
<table>{log}</table>
<h2>Last {min(90, int(S['breadth'].notna().sum()))} sessions: key values for checking</h2>
<div class="sub" style="margin-bottom:8px">For a periodic check against the Excel macro. "Source" shows whether a day came from your workbook (excel) or was computed here.
<a class="dl" href="recent_90_days.csv" download>Download as CSV</a> (opens in Excel).</div>
{audit_table(S, 90)}
<div class="foot">Data: NSE end-of-day bhavcopy and index files. Universe: NSE stocks with 50-day average traded value of ₹{cfg['universe']['min_avg_traded_value_rs']/1e7:,.0f} crore – ₹{cfg['universe']['max_avg_traded_value_rs']/1e7:,.0f} crore.
Updated {meta.get('updated','')}. {val_txt}<br>A guide for judgement, not a guarantee.</div>
</div></body></html>"""


def email(S: pd.DataFrame, cfg: dict, meta: dict, url: str = "") -> tuple:
    """(subject, html) — table-only layout so it renders in Gmail/Outlook."""
    S = S[S["breadth"].notna()]
    r = S.iloc[-1]
    status = r["status"] or "No signal"
    subject = f"Market dashboard {S.index[-1]:%d %b}: {status} · top {int(r['top_score'])}/6 · bottom {int(r['bottom_score'])}/6"
    td = f'style="padding:8px 10px;border-bottom:1px solid {LINE};font-family:{FONT};font-size:14px;color:{TXT}"'
    rows = "".join(
        f'<tr><td {td}>{no}. {html.escape(name)}</td>'
        f'<td {td}><span style="background:{col};color:{TXT_ON.get(col, TXT)};padding:3px 9px;border-radius:4px;font-weight:600">{html.escape(val)}</span></td>'
        f'<td {td}><span style="color:{MUTED};font-size:12px">{html.escape(hint)}</span></td></tr>'
        for no, name, val, col, kind, hint in signs(r, cfg))
    bot_on = ", ".join(n for n, on, _ in bottom_signs(r) if on) or "none"
    link = f'<p style="margin:16px 0 0"><a href="{html.escape(url)}" style="color:{WARM}">Open the full dashboard</a></p>' if url else ""
    stale = f'<p style="background:{HOT};color:#fff;padding:8px 12px;border-radius:6px">{html.escape(meta["stale"])}</p>' if meta.get("stale") else ""
    body = f"""<div style="background:{BG};padding:20px;font-family:{FONT};color:{TXT}">
<h2 style="margin:0 0 6px;color:{TXT}">{html.escape(status)}</h2>
<p style="margin:0 0 14px;color:{MUTED}">{S.index[-1]:%a %d %b %Y} · {html.escape(cfg['index_name'])} {r['close']:,.0f} · breadth {r['breadth']*100:.0f}%</p>
{stale}
<p style="margin:0 0 12px">Top score <b>{int(r['top_score'])}/6</b>{'' if r['near_high'] else ' (not near the high)'} · Bottom score <b>{int(r['bottom_score'])}/6</b> ·
Exit rule <b>{'ON' if r['exit_rule'] else 'off'}</b> · 5/10 EMA <b>{'above' if r['ema5_above_10'] else 'below'}</b></p>
<table cellspacing="0" cellpadding="0" style="width:100%;max-width:640px;background:{CARD};border-radius:8px">{rows}</table>
<p style="margin:14px 0 0;color:{MUTED}">Bottom signs on: {html.escape(bot_on)}</p>{link}</div>"""
    return subject, body
