"""Build the dashboard web page (docs/index.html) and the morning email body."""
import html
import math
import datetime as dt

import pandas as pd

BG, CARD, LINE, TXT, MUTED = "#FFFFFF", "#F5F7FA", "#DDE3EB", "#14213D", "#5B6478"
BODY, ACCENT, NEUTRAL = "#3A4458", "#B8641E", "#EDF0F4"
CALM, WARM, HOT, GOOD = "#DCE4EE", "#F2B04F", "#D9532F", "#2E9B6C"
TXT_ON = {CALM: "#34435F", WARM: "#14213D", HOT: "#FFFFFF", GOOD: "#FFFFFF", NEUTRAL: "#7A8296"}
FONT = "Inter,Segoe UI,Roboto,Helvetica,Arial,sans-serif"


def _band(v, lo, hi, reverse=False):
    """Calm / warm / hot for a value with two cut-offs (reverse: smaller is hotter)."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return NEUTRAL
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
        (2, "Late in the cycle", "no washout" if math.isnan(months) else f"{months:.1f} mo", HOT if math.isnan(months) else _band(r["days_since_washout"], 60, 120.5), "score", "since breadth was below 15% for 2+ days in a row"),
        (3, "Price sluggish", f"{r['range15']*100:.1f}%", _band(r["range15"] * 100, 5, 8, reverse=True), "score", "15-day high–low range"),
        (4, "Far above 50 EMA", f"{r['vs50']*100:+.1f}%", _band(r["vs50"] * 100, 4, 7), "caution", "index vs its 50 EMA"),
        (5, "Churn days", f"{int(r['churn_days20'])}", _band(r["churn_days20"], 2, 3), "score", "last 20 sessions: volume >1.2× 50-day avg, index move <0.5%"),
        (6, "Breadth divergence", f"{div:.0f} pts", _band(div, 10, 25), "score", f"breadth {r['breadth']*100:.0f}% vs peak {r['breadth_peak60']*100:.0f}%"),
        (7, "Sellers wake up", f"{r['rpp5']:.2f}", _band(r["rpp5"], 0.30, 0.45), "score", "reverse pivots / stock, 5 days"),
        (8, "5 vs 10 EMA", ema_txt, ema_col, "caution", f"gap {gap:+.2f}%"),
        (9, "Close to the high", "at the high" if below_high < 0.05 else f"{below_high:.1f}% below", _band(below_high, 2, 5, reverse=True), "gate", "60-session high · must be true"),
        (10, "My last 3 trades", "your call", NEUTRAL, "caution", "check your own book"),
    ]


# Colour cut-offs shown under each card: (red, amber, calm). Red on a scored card = that factor counts.
LEGEND = {
    1: ("25%+", "15–25%", "under 15%"),
    2: ("over 120 days (~4 mo)", "60–120 days", "under 60 days"),
    3: ("under 5%", "5–8%", "over 8%"),
    4: ("7%+ above", "4–7% above", "under 4% above"),
    5: ("3+ days", "2 days", "0–1 day"),
    6: ("25+ pts", "10–25 pts", "under 10 pts"),
    7: ("0.45+", "0.30–0.45", "under 0.30"),
    8: ("5 EMA below 10 EMA", "above by under 0.3%", "above by 0.3%+"),
    9: ("within 2% (gate open)", "2–5% below", "over 5% below"),
}


def legend_html(no, small=False):
    if no not in LEGEND:
        return ""
    fs = "11px" if small else "11.5px"
    dot = lambda c: f'<span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:{c};margin-right:4px;vertical-align:-1px;border:1px solid {LINE}"></span>'
    return "".join(f'<div style="font-size:{fs};color:{MUTED};line-height:1.45">{dot(c)}{html.escape(t)}</div>'
                   for c, t in zip((HOT, WARM, CALM), LEGEND[no]))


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




DEFAULT_TOPS = ["2021-08-02", "2022-01-17", "2022-09-13", "2022-12-14", "2024-02-07",
                "2024-09-23", "2025-07-16", "2025-11-03", "2026-02-11", "2026-09-08"]


def _tbl(head, rows, cls="ev"):
    h = "".join(f"<th>{x}</th>" for x in head)
    b = "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>" for r in rows)
    return f'<div class="scroll"><table class="{cls}"><tr>{h}</tr>{b}</table></div>'


def top_reference(S: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Each indicator's value on each past chart top (the close on that day)."""
    T = cfg["top"]
    rows = []
    for t in cfg.get("reference_tops", DEFAULT_TOPS):
        t = pd.Timestamp(t)
        if t not in S.index:
            k = S.index.searchsorted(t)
            if k >= len(S):
                continue
            t = S.index[k]
        r = S.loc[t]
        win = S[(S.index >= t - pd.Timedelta(days=21)) & (S.index <= t + pd.Timedelta(days=7))]
        rows.append(dict(
            date=t, run=r["run125"], days=r["days_since_washout"], rng=r["range15"], v50=r["vs50"],
            churn=r["churn_days20"], div=(r["breadth_peak60"] - r["breadth"]) * 100, rpp=r["rpp5"],
            ema=(r["ema5"] / r["ema10"] - 1), high=r["pct_from_60d_high"], score=r["top_score"],
            maxscore=win["top_score"].max(), caught=bool((win["top_score"] >= T["zone_score"]).any())))
    return pd.DataFrame(rows)


def _fmt_ref(R, col, f):
    v = R[col].dropna()
    if v.empty:
        return ""
    return f"At the {len(R)} past tops: median {f(v.median())}, range {f(v.min())} to {f(v.max())}."


def tops_reference_html(R: pd.DataFrame) -> str:
    if R.empty:
        return ""
    pct = lambda x: "" if pd.isna(x) else f"{x*100:+.1f}%"
    mo = lambda x: "none" if pd.isna(x) else f"{x:.0f} d ({x/30.4:.1f} mo)"
    rows = []
    for _, r in R.iterrows():
        rows.append([f"{r['date']:%d %b %Y}", pct(r["run"]), mo(r["days"]), f"{r['rng']*100:.1f}%", pct(r["v50"]),
                     f"{r['churn']:.0f}", f"{r['div']:.0f} pts", f"{r['rpp']:.2f}", pct(r["ema"]), pct(r["high"]),
                     f"{r['score']:.0f}", f"{r['maxscore']:.0f}", "✔ caught" if r["caught"] else "✘ missed"])
    med = R.median(numeric_only=True)
    rows.append(["<b>Median</b>", pct(med["run"]), mo(med["days"]), f"{med['rng']*100:.1f}%", pct(med["v50"]), f"{med['churn']:.0f}",
                 f"{med['div']:.0f} pts", f"{med['rpp']:.2f}", pct(med["ema"]), pct(med["high"]), "", "", ""])
    head = ["Top (close on the day)", "1 Big run (vs 6-mo low)", "2 Since washout", "3 15-day range", "4 vs 50 EMA",
            "5 Churn days (20)", "6 Breadth below 60d peak", "7 RPP5", "8 5 vs 10 EMA", "9 From 60d high",
            "Score that day", "Max score ±3 wks", "Zone"]
    return ('<div class="gsec"><h3>How the 10 past tops looked — reference values</h3>'
            '<div class="sub" style="margin:0 0 6px">Each indicator on the day of the chart top. "Max score ±3 wks" is the highest top score from 3 weeks before to 1 week after; "Zone" = top zone flagged in that window.</div>'
            + _tbl(head, rows) + "</div>")


def event_logs_html(S: pd.DataFrame, cfg: dict) -> str:
    T = cfg["top"]
    # 1. churn days
    c = S[S["churn_day"].fillna(False).astype(bool)].tail(25).iloc[::-1]
    churn = _tbl(["Date", "Index close", "Day move", "Volume vs 50d"],
                 [[f"{d:%d %b %Y}", f"{r['close']:,.0f}", f"{r['ret']*100:+.2f}%", f"{r['vol_vs50']:.2f}×"] for d, r in c.iterrows()])
    # 2. 5/10 EMA crosses
    x = S[S["ema_cross"] != 0]
    idx = list(x.index)
    rows = []
    for i in range(len(idx) - 1, max(-1, len(idx) - 21), -1):
        d = idx[i]; r = S.loc[d]
        held = (S.index.get_loc(idx[i + 1]) if i + 1 < len(idx) else len(S)) - S.index.get_loc(d)
        up = r["ema_cross"] > 0
        rows.append([f"{d:%d %b %Y}", ("<b style='color:#3FA37A'>5 crossed above 10</b>" if up else "<b style='color:#E0694A'>5 crossed below 10</b>"),
                     f"{r['close']:,.0f}", f"{held} sessions" + (" (so far)" if i == len(idx) - 1 else "")])
    cross = _tbl(["Date", "Cross", "Index close", "Lasted"], rows)
    # 3. divergence episodes
    on = (S["breadth"] < S["breadth_peak60"] - T["divergence_points"]).astype(int)
    starts = S.index[(on.diff().fillna(on) == 1)]
    rows = []
    for st in list(starts)[-20:][::-1]:
        seg = on[st:]
        end = seg.index[(seg == 0).argmax() - 1] if (seg == 0).any() else None
        w = S.loc[st:end] if end is not None else S.loc[st:]
        gap = ((w["breadth_peak60"] - w["breadth"]) * 100).max()
        r = S.loc[st]
        rows.append([f"{st:%d %b %Y}", f"{end:%d %b %Y}" if end is not None else "<b>still on</b>", f"{len(w)}",
                     f"{r['breadth']*100:.0f}%", f"{r['breadth_peak60']*100:.0f}%", f"{gap:.0f} pts", f"{r['pct_from_60d_high']*100:+.1f}%"])
    div = _tbl(["Turned on", "Turned off", "Sessions", "Breadth that day", "60d breadth peak", "Widest gap", "Index vs 60d high"], rows)
    return ('<h2>Event log</h2>'
            f'<div class="gsec"><h3>Last 25 churn days</h3><div class="sub" style="margin:0 0 6px">Volume above {T["churn_volume_min"]}× its 50-day average while the index moved less than {T["churn_move_max"]*100:g}%. Newest first.</div>{churn}</div>'
            f'<div class="gsec"><h3>Last 20 crossovers of the 5 and 10 EMA</h3><div class="sub" style="margin:0 0 6px">Index 5-day EMA vs 10-day EMA. Newest first.</div>{cross}</div>'
            f'<div class="gsec"><h3>Last 20 times breadth divergence turned on</h3><div class="sub" style="margin:0 0 6px">Breadth fell more than {T["divergence_points"]*100:g} points below its 60-session peak (T4). Newest first. A divergence near the index high is the warning; far below the high it is just a correction.</div>{div}</div>')


def guide_html(cfg: dict, S: pd.DataFrame = None) -> str:
    """Plain-language reference: every rule on the page, with the numbers taken from config.json."""
    T, B, U = cfg["top"], cfg["bottom"], cfg["universe"]
    R = top_reference(S, cfg) if S is not None else pd.DataFrame()
    ref = (lambda col, f: f'<br><span class="ref">{_fmt_ref(R, col, f)}</span>') if not R.empty else (lambda col, f: "")
    P1 = lambda x: f"{x*100:+.1f}%"
    pc = lambda x: f"{x*100:g}%"
    nw = int(B.get("washout_min_days", 1))
    lo, hi = U["min_avg_traded_value_rs"] / 1e7, U["max_avg_traded_value_rs"] / 1e7
    sec = lambda title, rows: (f'<div class="gsec"><h3>{title}</h3><table class="gt">'
                               + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows) + "</table></div>")
    status = sec("Status line (top box) — checked in this order", [
        ("<b>BUY CONFIRMED</b>", f"Bottom score reached {B['zone_score']}+ at some point in the last 15 sessions, and today the index "
                                 "closed back above its 21 EMA after being at or below it yesterday. The bottom has been tested and price has turned up."),
        ("<b>TOP ZONE</b>", f"Top score is {T['zone_score']} or more out of 6, and the index is within {pc(T['near_high_pct'])} of its 60-session high. "
                            "Conditions look like past market tops."),
        ("<b>BOTTOM ZONE</b>", f"Bottom score is {B['zone_score']} or more out of 6. Selling looks exhausted, but price has not turned yet."),
        ("<b>EXIT RULE ON</b>", f"Breadth below {pc(cfg['exit_breadth'])} AND sellers outnumber buyers (net pocket pivots below zero). The market is weak."),
        ("<b>NO SIGNAL</b>", "None of the above."),
    ])
    top = sec(f"Top score — 6 factors, zone at {T['zone_score']}+ (solid-border boxes)", [
        ("Gate · 9 Close to the high", f"Index close within {pc(T['near_high_pct'])} of its highest close in the last 60 sessions. "
                                        "If this is not true, the Top score box still shows how many of the 6 factors are on, marked \"not near the high — not counted yet\", and no TOP ZONE can trigger." + ref("high", P1)),
        ("T1 · 1 Big run up", f"Index close more than {pc(T['big_run_min'])} above the lowest low of the previous 125 sessions (about 6 months)." + ref("run", P1)),
        ("T2 · 3 Price sluggish", f"Highest close ÷ lowest close over the last 15 sessions is less than {pc(T['stall_range_max'])} apart. Price has stalled." + ref("rng", lambda x: f"{x*100:.1f}%")),
        ("T3 · 5 Churn days", f"{T['churn_days_min']}+ churn days in the last 20 sessions. A churn day = total shares traded across the universe is more than "
                              f"{T['churn_volume_min']}× its 50-day average, while the index closes less than {pc(T['churn_move_max'])} up or down. "
                              "Heavy volume that does not move price — distribution." + ref("churn", lambda x: f"{x:.0f} days")),
        ("T4 · 6 Breadth divergence", f"Breadth is more than {T['divergence_points']*100:g} points below its highest level of the last 60 sessions. "
                                      "The index is near its high but fewer stocks are taking part." + ref("div", lambda x: f"{x:.0f} pts")),
        ("T5 · 7 Sellers wake up", f"Reverse pocket pivots over the last 5 sessions, per stock, above {T['sellers_rpp_min']}. Big volume on down days." + ref("rpp", lambda x: f"{x:.2f}")),
        ("T6 · 2 Late in the cycle", f"More than {T['late_cycle_days']} calendar days since the last washout (or no washout on record). "
                                     "Rallies this old are more fragile." + ref("days", lambda x: f"{x:.0f} days ({x/30.4:.1f} months)")),
    ])
    caution = sec("Caution boxes — context only, never scored (dashed border)", [
        ("4 Far above 50 EMA", f"Index more than {pc(cfg['caution']['far_above_50ema'])} above its 50 EMA = stretched; a 1–2 week pullback is common." + ref("v50", P1)),
        ("8 5 vs 10 EMA", "5-day EMA below the 10-day EMA = short-term momentum has turned down. Use alongside the score, not on its own." + ref("ema", lambda x: f"{x*100:+.2f}%")),
        ("10 My last 3 trades", "Your own check: if your last three trades failed, the market may be turning before the numbers show it."),
    ])
    bottom = sec(f"Bottom score — 6 factors, zone at {B['zone_score']}+ (chips under Bottom signs; green = on)", [
        ("B1 Washout", f"Breadth fell below {pc(B['washout_breadth'])} on any day in the last 10 sessions."),
        ("B2 Capitulation", f"Reverse pocket pivots per stock (5-day) went above {B['capitulation_rpp']} on any day in the last 10 sessions. Mass selling on volume."),
        ("B3 Oversold", f"Index closed more than {pc(B['oversold_vs_21ema'])} below its 21 EMA on any day in the last 10 sessions."),
        ("B4 Depth", f"Index is more than {pc(B['depth_vs_125d_high'])} below its highest close of the last 125 sessions."),
        ("B5 Panic volume", f"On any day in the last 10 sessions, volume was more than {B['panic_volume_min']}× the 50-day average while the index fell more than {pc(B['panic_move'])}."),
        ("B6 Sellers fading", f"Today's 5-day reverse pocket pivots per stock are less than {pc(B['sellers_fading_ratio'])} of their peak in the last 10 sessions. Selling is drying up."),
    ])
    terms = sec("Terms", [
        ("Universe", f"All NSE stocks in the EQ and BE series (ETFs, index funds and names in data/exclude_symbols.txt left out) whose average daily traded value over the last 50 sessions is between ₹{lo:g} Cr and ₹{hi:,.0f} Cr, "
                     "with some trading on every one of those 50 days. Traded value = volume × average of open and close. Same rule as the Excel macro."),
        ("Index", f"{cfg['index_name']} (NSE closing values)."),
        ("Breadth", "% of universe stocks whose close is above their own 21-day EMA."),
        ("Washout", f"Breadth below {pc(B['washout_breadth'])} on {nw} trading day{'s' if nw > 1 else ''} in a row. Resets the late-cycle clock (T6). "
                    "(The bottom factor B1 counts any single day.)"),
        ("Pocket pivot (PP)", "Stock closes up (above its open or above yesterday's close) on volume higher than any down-day volume of the previous 10 sessions. A buyer footprint."),
        ("Reverse pocket pivot (RPP)", "Stock closes down (below its open or below yesterday's close) on volume higher than any up-day volume of the previous 10 sessions. A seller footprint."),
        ("PP / RPP per stock, 5 days", "Number of PPs (or RPPs) over the last 5 sessions ÷ average number of stocks in the universe."),
        ("Net pocket pivots", "5-day PP per stock minus 5-day RPP per stock. Below zero = sellers are winning."),
        ("EMA", "Exponential moving average of closes. 21 EMA for stocks starts from the simple average of the first 21 closes, as in the macro."),
        ("Volume vs 50d", "Total shares traded across the universe today ÷ average daily total of the last 50 sessions."),
    ])
    colours = sec("Colours", [
        ("Red", "On a solid-border box: that factor counts in the top score. On box 9: the gate is open. On dashed boxes: the caution is live."),
        ("Amber", "Getting close to the trigger — watch it."),
        ("Calm (slate)", "Well away from the trigger."),
        ("Green chip", "That bottom factor is on."),
    ])
    data = sec("Data and timing", [
        ("Source", "NSE end-of-day files (full bhavcopy and index closing values), downloaded automatically. No Excel needed."),
        ("Refresh", "Tuesday to Saturday mornings at about 6:15 and 8:45 IST, with the previous session's data. If NSE has not published yet, the next run picks it up."),
        ("Check against Excel", "The footer compares the dashboard with the macro's own numbers wherever both exist."),
    ])
    return f'<details class="guide" open><summary>How to read this dashboard — definitions</summary>{status}{top}{tops_reference_html(R)}{caution}{bottom}{terms}{colours}{data}</details>'


def bottom_signs(r: pd.Series):
    return [
        ("Washout", r["B1_washout"], "breadth <15% in last 10 days"),
        ("Capitulation", r["B2_capitulation"], "reverse pivots >0.80 in 10 days"),
        ("Oversold", r["B3_oversold"], ">5% below 21 EMA in 10 days"),
        ("Depth", r["B4_depth"], ">10% below 125-day high"),
        ("Panic volume", r["B5_panic"], "1.3× volume on a −1.5% day"),
        ("Sellers fading", r["B6_fading"], "reverse pivots <70% of 10-day peak"),
    ]



def _zone_labels(idx, zones, gap=5):
    """Date tags for each top/bottom zone episode (episodes less than `gap` sessions apart are joined)."""
    n = len(idx); eps = []
    for i, z in enumerate(zones):
        if not z:
            continue
        if eps and eps[-1][0] == z and i - eps[-1][2] <= gap:
            eps[-1][2] = i
        else:
            eps.append([z, i, i])
    out, flow, last_right = [], [], {0: -99, 1: -99}
    for z, a, b in eps:
        left = 100 * a / max(n - 1, 1)
        txt = f"{idx[a]:%d %b}" + (f"–{idx[b]:%d %b}" if b > a else "")
        r = 0 if left > last_right[0] + 1 else 1      # second row if it would overlap
        last_right[r] = left + len(txt) * 0.62
        col = TXT_ON.get(z, "#fff")
        pos = f"left:{left:.2f}%" if left < 80 else f"right:{100-left-0.5:.2f}%"
        out.append(f'<span class="zt" style="{pos};top:{r*20}px;background:{z};color:{col}">{txt}</span>')
        flow.append(f'<span class="zt2" style="background:{z};color:{col}">{txt}</span>')
    return "".join(out) + f'</div><div class="zlist">{"".join(flow)}'



def _month_labels(idx):
    n = len(idx); out = []
    for i in range(1, n):
        if idx[i].month != idx[i - 1].month and i < n - 8:
            lab = f"{idx[i]:%b}" + (f" {idx[i]:%y}" if idx[i].month == 1 else "")
            out.append(f'<span class="{"alt" if len(out) % 2 else ""}" style="left:{100*i/max(n-1,1):.2f}%">{lab}</span>')
    return "".join(out)


def _status_colour(s):
    return {"TOP ZONE": HOT, "EXIT RULE ON": HOT, "BOTTOM ZONE": GOOD, "BUY CONFIRMED": GOOD}.get(s, CALM)


def _spark(x, y, w, h, colour, y_lines=(), fill_zones=None, ymin=None, ymax=None, step=False, tips=None, months=False):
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
                tip = f"<title>{html.escape(tips[i])}</title>" if tips else ""
                parts.append(f'<rect x="{X(i)-(w-8)/n/2:.1f}" y="0" width="{(w-8)/n+0.6:.1f}" height="{h}" fill="{z}" opacity="0.28">{tip}</rect>')
    if months:
        for i in range(1, n):
            if x[i].month != x[i - 1].month:
                parts.append(f'<line x1="{X(i):.1f}" x2="{X(i):.1f}" y1="0" y2="{h}" stroke="{LINE}" stroke-width="1"/>')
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



RATIO_RULES = dict(avg=50, peak=60, slope=10, bloated=0.04, red_gap=-0.02, red_peak=-0.03, warn_score=3)


def ratio_frame(S: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Smallcap index ÷ Nifty 50 ratio, its 50-day average, gap, distance from its 60-day peak, and zone."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "data" / "other_indices.csv"
    if not f.exists():
        return pd.DataFrame()
    o = pd.read_csv(f, parse_dates=["date"]).set_index("date")
    if "Nifty 50" not in o.columns:
        return pd.DataFrame()
    q = RATIO_RULES
    d = S[["close", "top_raw", "near_high"]].join(o["Nifty 50"].rename("n50"), how="inner").dropna(subset=["n50"])
    d["R"] = d["close"] / d["n50"] * 1000
    d["avg"] = d["R"].rolling(q["avg"]).mean()
    d["gap"] = d["R"] / d["avg"] - 1
    d["slope"] = d["avg"] / d["avg"].shift(q["slope"]) - 1
    d["vs_peak"] = d["R"] / d["R"].rolling(q["peak"]).max() - 1

    def zone(r):
        if pd.isna(r["gap"]) or pd.isna(r["vs_peak"]):
            return ""
        if r["gap"] < q["red_gap"] or r["vs_peak"] < q["red_peak"]:
            return "LAGGING"
        if r["gap"] > q["bloated"]:
            return "BLOATED"
        if r["gap"] < 0 and pd.notna(r["slope"]) and r["slope"] < 0:
            return "FADING"
        return "LEADING" if r["gap"] >= 0 else "NEUTRAL"
    d["zone"] = d.apply(zone, axis=1)
    d["warning"] = (d["zone"] == "LAGGING") & d["near_high"].astype(bool) & (d["top_raw"] >= q["warn_score"])
    return d


ZONE_COL = {"LAGGING": HOT, "BLOATED": WARM, "FADING": WARM, "LEADING": CALM, "NEUTRAL": CALM, "": NEUTRAL}
ZONE_TXT = {"LAGGING": "Small caps lagging Nifty", "BLOATED": "Small caps stretched vs Nifty", "FADING": "Leadership fading",
            "LEADING": "Small caps leading", "NEUTRAL": "In line with Nifty", "": "—"}


def _ratio_chart(d, w=1000, h=170):
    d = d.dropna(subset=["avg"])
    n = len(d)
    if n < 2:
        return ""
    lo, hi = min(d["R"].min(), d["avg"].min()), max(d["R"].max(), d["avg"].max())
    pad = (hi - lo) * 0.06 or 1
    lo, hi = lo - pad, hi + pad
    X = lambda i: 4 + (w - 8) * i / (n - 1)
    Y = lambda v: h - (v - lo) / (hi - lo) * h
    bw = (w - 8) / n + 0.6
    parts = []
    for i, z in enumerate(d["zone"]):
        if z in ("LAGGING", "BLOATED", "FADING"):
            parts.append(f'<rect x="{X(i)-bw/2:.1f}" y="0" width="{bw:.1f}" height="{h}" fill="{ZONE_COL[z]}" opacity="0.22"><title>{d.index[i]:%d %b %Y} · {ZONE_TXT[z]}</title></rect>')
    for i in range(1, n):
        if d.index[i].month != d.index[i - 1].month:
            parts.append(f'<line x1="{X(i):.1f}" x2="{X(i):.1f}" y1="0" y2="{h}" stroke="{LINE}"/>')
    pts = lambda col: " ".join(f"{X(i):.1f},{Y(v):.1f}" for i, v in enumerate(d[col]))
    parts.append(f'<polyline points="{pts("avg")}" fill="none" stroke="{MUTED}" stroke-width="1.6" stroke-dasharray="5,4" vector-effect="non-scaling-stroke"/>')
    parts.append(f'<polyline points="{pts("R")}" fill="none" stroke="#3B5BDB" stroke-width="2" vector-effect="non-scaling-stroke"/>')
    return f'<svg viewBox="0 0 {w} {h}" preserveAspectRatio="none" style="width:100%;height:{h}px;display:block">{"".join(parts)}</svg>'


def ratio_section(S: pd.DataFrame, cfg: dict) -> str:
    d = ratio_frame(S, cfg)
    if d.empty or d["gap"].dropna().empty:
        return ('<h2>Small caps vs Nifty 50 <span class="sub">(context only, not scored)</span></h2>'
                '<div class="sub">Nifty 50 history is still loading. This section fills in after the next run.</div>')
    q = RATIO_RULES
    r = d.iloc[-1]
    prev = d.iloc[-3:-1][::-1]
    def tile(title, val, fmt, col, sub):
        hist = "".join(f'<span>{i:%d %b}: <b>{fmt(p[val])}</b></span>' for i, p in prev.iterrows())
        return (f'<div class="card" style="border:1.5px dashed {TXT}"><div class="ct">{title}</div>'
                f'<div class="cv" style="background:{col};color:{TXT_ON.get(col, TXT)}">{fmt(r[val])}</div>'
                f'<div class="hist">{hist}</div><div class="sub">{sub}</div></div>')
    pct = lambda x: f"{x*100:+.1f}%"
    gap_col = HOT if r["gap"] < q["red_gap"] else (WARM if r["gap"] > q["bloated"] or r["gap"] < 0 else CALM)
    pk_col = HOT if r["vs_peak"] < q["red_peak"] else (WARM if r["vs_peak"] < -0.015 else CALM)
    sl_col = WARM if r["slope"] < 0 else CALM
    zone_card = (f'<div class="card" style="border:1.5px dashed {TXT}"><div class="ct">Reading</div>'
                 f'<div class="cv" style="background:{ZONE_COL[r["zone"]]};color:{TXT_ON.get(ZONE_COL[r["zone"]], TXT)}">{r["zone"].title()}</div>'
                 f'<div class="hist">' + "".join(f'<span><i style="background:{ZONE_COL[p["zone"]]}"></i>{i:%d %b}: <b>{p["zone"].title()}</b></span>' for i, p in prev.iterrows()) +
                 f'</div><div class="sub">{ZONE_TXT[r["zone"]]}</div></div>')
    cards = (zone_card
             + tile("Ratio", "R", lambda x: f"{x:,.1f}", CALM, "Smallcap 100 ÷ Nifty 50 × 1,000")
             + tile("Gap vs 50-day avg", "gap", pct, gap_col, f"red below {q['red_gap']*100:.0f}% · amber above +{q['bloated']*100:.0f}% or below 0")
             + tile("Ratio vs its 60-day peak", "vs_peak", pct, pk_col, f"red {q['red_peak']*100:.0f}% or more below its peak")
             + tile("50-day avg trend (10 days)", "slope", lambda x: f"{x*100:+.2f}%", sl_col, "falling = small-cap leadership fading"))
    warn = (f'<div style="background:{HOT};color:#fff;padding:9px 14px;border-radius:8px;margin:10px 0;font-weight:600">'
            f'Combined warning: small caps lagging Nifty while the index is near its high and the top score is {int(r["top_raw"])}/6. '
            f'In 2021–26, 44% of such days saw a 7%+ fall within 4 weeks (vs 10% otherwise).</div>') if r["warning"] else ""
    rules = ('<div class="sub" style="margin-top:8px;line-height:1.6"><b>Benchmarks</b> · '
             f'<span style="color:{HOT};font-weight:600">Lagging (red)</span>: gap below {q["red_gap"]*100:.0f}% or ratio {abs(q["red_peak"])*100:.0f}%+ below its 60-day peak · '
             f'<span style="color:{ACCENT};font-weight:600">Stretched (amber)</span>: gap above +{q["bloated"]*100:.0f}% · '
             f'<span style="color:{ACCENT};font-weight:600">Fading (amber)</span>: gap below 0 with the 50-day average falling · '
             'Leading / in line: otherwise. '
             f'Context only: on its own, "lagging" shows up on ~44% of days. It matters when the index is near its high and the top score is {q["warn_score"]}+ — then it is flagged above.</div>')
    C = d.iloc[-cfg.get("history_days_on_charts", 250):]
    return (f'<h2>Small caps vs Nifty 50 <span class="sub">(context only, not scored)</span></h2>'
            f'{warn}<div class="cards rcards">{cards}</div>'
            f'<div class="chart"><div class="lab">Ratio (blue) vs its 50-day average (dashed) · red shading = lagging, amber = stretched or fading</div>'
            f'{_ratio_chart(C)}<div class="mtags">{_month_labels(C.index)}</div></div>{rules}')



def candle_chart(S: pd.DataFrame, n: int = 130) -> str:
    """Smallcap index candlesticks with universe volume; churn days marked with a face."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "data" / "history.csv"
    if not f.exists():
        return ""
    h = pd.read_csv(f, parse_dates=["date"]).set_index("date")[["open", "high", "low", "vol_day_cnt", "vol50_cnt"]]
    d = S[["close", "ret", "vol_vs50", "churn_day"]].join(h, how="left").iloc[-n:].copy()
    need = {"open", "high", "low", "close"}
    if not need.issubset(d.columns) or d[list(need)].isna().all().any():
        return ""
    d = d.dropna(subset=list(need))
    m = len(d)
    W, H, VH = 1000, 300, 90
    lo, hi = d["low"].min(), d["high"].max()
    pad = (hi - lo) * 0.10
    lo, hi = lo - pad * 0.4, hi + pad
    X = lambda i: 6 + (W - 12) * (i + 0.5) / m
    Y = lambda v: H - (v - lo) / (hi - lo) * H
    bw = max((W - 12) / m * 0.62, 1.5)
    up_c, dn_c = "#1E8A5A", "#D94A3A"
    g, vbars = [], []
    vmax = (d["vol_day_cnt"].max() or 1) * 1.05
    avg = d["vol50_cnt"] / 50
    for i, (dt_, r) in enumerate(d.iterrows()):
        c = up_c if r["close"] >= r["open"] else dn_c
        x = X(i)
        g.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{Y(r["high"]):.1f}" y2="{Y(r["low"]):.1f}" stroke="{c}" stroke-width="1" vector-effect="non-scaling-stroke"/>')
        y1, y2 = Y(max(r["open"], r["close"])), Y(min(r["open"], r["close"]))
        g.append(f'<rect x="{x-bw/2:.1f}" y="{y1:.1f}" width="{bw:.1f}" height="{max(y2-y1, 0.8):.1f}" fill="{c}"><title>{dt_:%d %b %Y} · O {r["open"]:,.0f} H {r["high"]:,.0f} L {r["low"]:,.0f} C {r["close"]:,.0f}</title></rect>')
        if pd.notna(r.get("vol_day_cnt")):
            vh = r["vol_day_cnt"] / vmax * VH
            churn = bool(r.get("churn_day", False))
            vbars.append(f'<rect x="{x-bw/2:.1f}" y="{VH-vh:.1f}" width="{bw:.1f}" height="{vh:.1f}" fill="{c}" opacity="{0.95 if churn else 0.45}">'
                         f'<title>{dt_:%d %b %Y} · volume {r["vol_vs50"]:.2f}× 50-day avg{" · CHURN DAY" if churn else ""}</title></rect>')
    for i in range(1, m):
        if d.index[i].month != d.index[i - 1].month:
            g.insert(0, f'<line x1="{X(i)-((W-12)/m)/2:.1f}" x2="{X(i)-((W-12)/m)/2:.1f}" y1="0" y2="{H}" stroke="{LINE}"/>')
    ap = " ".join(f"{X(i):.1f},{VH - a / vmax * VH:.1f}" for i, a in enumerate(avg) if pd.notna(a))
    vbars.append(f'<polyline points="{ap}" fill="none" stroke="#3B5BDB" stroke-width="1.6" vector-effect="non-scaling-stroke"/>')
    faces, last_i, lift = [], -99, 0
    for i, (dt_, r) in enumerate(d.iterrows()):
        if bool(r.get("churn_day", False)):
            lift = lift + 20 if i - last_i <= 2 else 0   # stack faces on neighbouring days
            last_i = i
            faces.append(f'<span class="face" title="Churn day {dt_:%d %b %Y}: volume {r["vol_vs50"]:.2f}× avg, index {r["ret"]*100:+.2f}%" '
                         f'style="left:{100 * X(i) / W:.2f}%;top:{max(Y(r["high"]) - 26 - lift, 0):.0f}px">😠</span>')
    months = "".join(f'<span style="left:{100 * X(i) / W:.2f}%">{d.index[i]:%b}</span>' for i in range(1, m) if d.index[i].month != d.index[i - 1].month)
    step = next(x for x in (100, 200, 250, 500, 1000, 2000, 2500, 5000) if (hi - lo) / x <= 6)
    ticks = [v for v in range(int(lo // step + 1) * step, int(hi), step)]
    yt = "".join(f'<span style="top:{Y(v) - 7:.0f}px">{v:,.0f}</span>' for v in ticks)
    g = [f'<line x1="0" x2="{W}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}" stroke-dasharray="2,4"/>' for v in ticks] + g
    n_churn = int(d["churn_day"].astype(bool).sum()) if "churn_day" in d else 0
    return (f'<div class="chart"><div class="lab">Smallcap 100 · daily candles · last {m} sessions (~6 months) · 😠 = churn day ({n_churn} in this window) · hover for details</div>'
            f'<div class="sub" style="margin:-2px 0 8px">Churn days are judged on the <b>whole market</b>, not the index alone: total shares traded across all ~1,500 stocks in your universe '
            f'above 1.2× their 50-day average, on a day the index moved less than 0.5%. The bars below show that whole-market volume (blue line = its 50-day average); '
            f'the faces are only drawn on the index candles for reference.</div>'
            f'<div class="cwrap"><svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" style="width:100%;height:{H}px;display:block">{"".join(g)}</svg>'
            f'{"".join(faces)}<div class="yax">{yt}</div></div>'
            f'<svg viewBox="0 0 {W} {VH}" preserveAspectRatio="none" style="width:100%;height:{VH}px;display:block;margin-top:6px">{"".join(vbars)}</svg>'
            f'<div class="mtags">{months}</div></div>')


def page(S: pd.DataFrame, cfg: dict, meta: dict) -> str:
    S = S[S["breadth"].notna()]
    r = S.iloc[-1]
    prev = S.iloc[-2]
    asof = S.index[-1].strftime("%a %d %b %Y")
    status = r["status"] or "NO SIGNAL"
    chg = (r["close"] / prev["close"] - 1) * 100
    tz, bz = cfg["top"]["zone_score"], cfg["bottom"]["zone_score"]
    top_col = HOT if r["top_score"] >= tz else (WARM if r["top_score"] == tz - 1 else CALM)  # gate open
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
        tile("Top score", f"{int(r['top_raw'])} / 6", top_col if r["near_high"] else (CALM if r["top_raw"] < tz - 1 else WARM),
             f"zone at {tz}+" if r["near_high"] else f"not near the high ({abs(r['pct_from_60d_high'])*100:.1f}% below) — not counted yet"),
        tile("Bottom score", f"{int(r['bottom_score'])} / 6", bot_col, f"zone at {bz}+"),
        tile("Exit rule", "ON" if r["exit_rule"] else "off", HOT if r["exit_rule"] else CALM, "breadth <30% and sellers > buyers"),
        tile("5 vs 10 EMA", "Above" if r["ema5_above_10"] else "Below", CALM if r["ema5_above_10"] else HOT, cross_txt),
    ])

    cards = []
    prev = [(S.index[-1 - k], {x[0]: x for x in signs(S.iloc[-1 - k], cfg)}) for k in (1, 2) if len(S) > k]
    for no, name, val, col, kind, hint in signs(r, cfg):
        border = {"score": f"1.5px solid {TXT}", "gate": "1.5px solid transparent", "caution": f"1.5px dashed {TXT}"}[kind]
        hist = ""
        if no != 10 and prev:
            hist = '<div class="hist">' + "".join(
                f'<span><i style="background:{p[no][3]}"></i>{d:%d %b}: <b>{html.escape(p[no][2])}</b></span>' for d, p in prev) + "</div>"
        cards.append(f'<div class="card" style="border:{border}"><div class="ct"><span class="no">{no}</span>{html.escape(name)}</div>'
                     f'<div class="cv" style="background:{col};color:{TXT_ON.get(col, TXT)}">{html.escape(val)}</div>{hist}'
                     f'<div class="sub">{html.escape(hint)}</div>'
                     f'<div class="leg">{legend_html(no)}</div></div>')
    bots = "".join(f'<div class="bchip" style="background:{GOOD if on else CALM};color:{"#fff" if on else TXT}">'
                   f'<b>{html.escape(n)}</b><span>{html.escape(h)}</span></div>' for n, on, h in bottom_signs(r))

    N = cfg.get("history_days_on_charts", 250)
    C = S.iloc[-N:]
    zones = [HOT if t >= tz and nh else (GOOD if b >= bz else None) for t, b, nh in zip(C["top_score"], C["bottom_score"], C["near_high"])]
    tips = [f"{d:%d %b %Y} · close {c:,.0f} · top {t:.0f}/6 · bottom {b:.0f}/6" for d, c, t, b in zip(C.index, C["close"], C["top_score"], C["bottom_score"])]
    ch_index = _spark(C.index, C["close"], 1000, 190, TXT, fill_zones=zones, tips=tips, months=True)
    zone_tags, month_tags = _zone_labels(C.index, zones), _month_labels(C.index)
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

    site = cfg.get("site_url", "").rstrip("/") + "/"
    desc = (f"{S.index[-1]:%d %b %Y}: {status.title()} · top score {int(r['top_raw'])}/6{'' if r['near_high'] else ' (not near high)'} · bottom score {int(r['bottom_score'])}/6 · "
            f"breadth {r['breadth']*100:.0f}%. Breadth, pocket pivots and churn for Indian small caps, refreshed every morning.")
    img = site + "og-image.jpg"
    share_tags = (f'<meta name="description" content="{html.escape(desc)}">\n'
                  f'<meta property="og:type" content="website">\n'
                  f'<meta property="og:site_name" content="KP’s Market Top &amp; Bottom Dashboard">\n'
                  f'<meta property="og:title" content="KP’s Market Top &amp; Bottom Dashboard">\n'
                  f'<meta property="og:description" content="{html.escape(desc)}">\n'
                  f'<meta property="og:url" content="{html.escape(site)}">\n'
                  f'<meta property="og:image" content="{html.escape(img)}">\n'
                  f'<meta property="og:image:secure_url" content="{html.escape(img)}">\n'
                  f'<meta property="og:image:type" content="image/jpeg">\n'
                  f'<meta property="og:image:width" content="1200">\n'
                  f'<meta property="og:image:height" content="630">\n'
                  f'<meta property="og:image:alt" content="Market Top and Bottom Dashboard: small-cap index with top and bottom zones">\n'
                  f'<meta name="twitter:card" content="summary_large_image">\n'
                  f'<meta name="twitter:image" content="{html.escape(img)}">') if site != "/" else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>KP’s Market Top &amp; Bottom Dashboard</title>
<link rel="icon" type="image/svg+xml" href="favicon.svg">
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png">
<link rel="apple-touch-icon" sizes="180x180" href="apple-touch-icon.png">
<meta name="theme-color" content="#FFFFFF">
{share_tags}
<style>
body{{margin:0;background:{BG};color:{TXT};font-family:{FONT}}}
.wrap{{max-width:1180px;margin:0 auto;padding:28px 20px 40px}}
h1{{font-size:28px;margin:0 0 4px;letter-spacing:-.3px}} h2{{font-size:17px;margin:28px 0 10px;color:{TXT}}}
.meta{{color:{MUTED};font-size:14px}} .warn{{background:{HOT};color:#fff;padding:10px 14px;border-radius:8px;margin:14px 0;font-size:14px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-top:18px}}
.tile{{background:{CARD};border-radius:12px;border:1px solid {LINE};padding:14px}} .lab{{font-size:12px;color:{MUTED};text-transform:uppercase;letter-spacing:.7px;font-weight:600}}
.val{{font-size:22px;font-weight:700;border-radius:8px;padding:8px 10px;margin:8px 0 6px;text-align:center}}
.sub{{font-size:12.5px;color:{MUTED};line-height:1.35}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}}
.card{{background:{CARD};border-radius:12px;border:1px solid {LINE};padding:13px;display:flex;flex-direction:column;gap:8px}}
.ct{{font-weight:600;font-size:15px;display:flex;align-items:center;gap:8px}}
.no{{display:inline-flex;width:24px;height:24px;border-radius:12px;background:{TXT};color:{BG};font-size:12px;align-items:center;justify-content:center;flex-shrink:0}}
.guide{{background:{CARD};border-radius:12px;border:1px solid {LINE};padding:14px 18px;margin-top:28px}} .guide summary{{font-size:17px;font-weight:700;cursor:pointer}}
.gsec h3{{font-size:14.5px;margin:18px 0 6px;color:{ACCENT}}} .gt{{width:100%;border-collapse:collapse;font-size:13.5px;line-height:1.45}}
.gt td{{padding:6px 8px;border-top:1px solid {LINE};vertical-align:top}} .gt td:first-child{{width:28%;color:{TXT};font-weight:600}} .gt td:last-child{{color:{BODY}}}
@media(max-width:640px){{.gt td{{display:block;width:auto!important;border:0;padding:3px 0}} .gt tr{{display:block;border-top:1px solid {LINE};padding:6px 0}}}}
.scroll{{overflow-x:auto}} .ev{{font-size:12.5px;border-collapse:collapse;width:100%}} .ev td{{padding:5px 8px;border-top:1px solid {LINE};color:{BODY}}} .ev th{{background:{LINE};color:{TXT};text-align:left;padding:6px 8px;font-weight:600;white-space:nowrap}} .ev td{{white-space:nowrap;width:auto!important}} .ref{{color:{ACCENT};font-size:12.5px}}
.hist{{display:flex;gap:10px;flex-wrap:wrap;font-size:11.5px;color:{MUTED};margin:5px 0 2px}} .hist i{{display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:4px;border:1px solid {LINE};vertical-align:0}} .hist b{{color:{TXT};font-weight:600}}
.rcards{{grid-template-columns:repeat(5,minmax(0,1fr))}} @media(max-width:640px){{.rcards{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
.cwrap{{position:relative}} .face{{position:absolute;transform:translateX(-50%);font-size:18px;line-height:1;cursor:default}} .yax span{{position:absolute;right:2px;font-size:10.5px;color:{MUTED};background:{CARD};padding:0 2px}}
.leg{{border-top:1px solid {LINE};padding-top:6px;margin-top:auto}} .leg:empty{{display:none}}
.cv{{font-size:17px;font-weight:700;border-radius:6px;padding:7px;text-align:center}}
.bots{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px}}
.bchip{{border-radius:10px;padding:10px 12px;display:flex;flex-direction:column;gap:3px;font-size:14px}} .bchip span{{font-size:12px;opacity:.85}}
.ztags{{position:relative;height:42px}} .zt{{position:absolute;font-size:11px;font-weight:600;padding:1px 6px;border-radius:5px;white-space:nowrap}}
.zlist{{display:none}} .zt2{{display:inline-block;font-size:11px;font-weight:600;padding:1px 6px;border-radius:5px;margin:0 4px 4px 0}}
@media(max-width:640px){{.ztags{{display:none}} .zlist{{display:block;margin-bottom:6px}} .mtags .alt{{display:none}}}}
.mtags{{position:relative;height:16px;font-size:11px;color:{MUTED}}} .mtags span{{position:absolute;transform:translateX(-50%)}}
.chart{{background:{CARD};border-radius:12px;border:1px solid {LINE};padding:12px 14px;margin-bottom:12px}} .chart .lab{{margin-bottom:6px}}
.axis{{display:flex;justify-content:space-between;font-size:12px;color:{MUTED};margin-top:4px}}
table{{width:100%;border-collapse:collapse;background:{CARD};border-radius:12px;overflow:hidden;font-size:14px;border:1px solid {LINE}}}
td{{padding:9px 12px;border-bottom:1px solid {LINE}}} .pill{{padding:3px 9px;border-radius:5px;font-weight:600;font-size:12.5px}}
.foot{{color:{MUTED};font-size:12.5px;margin-top:26px;line-height:1.5}}
.audit{{overflow:auto;max-height:620px;border-radius:12px}} .audit table{{font-size:12.5px;white-space:nowrap}}
.audit th{{position:sticky;top:0;background:{LINE};text-align:right;padding:8px 10px;font-weight:600}} .audit td{{text-align:right;padding:6px 10px}}
.audit th:first-child,.audit td:first-child{{text-align:left;position:sticky;left:0;background:{CARD}}} .audit th:first-child{{background:{LINE};z-index:2}}
a.dl{{color:{ACCENT}}}
.legend span{{display:inline-block;padding:2px 9px;border-radius:4px;margin-right:4px;font-size:12px;font-weight:600}}
</style></head><body><div class="wrap">
<h1>KP’s Market Top &amp; Bottom Dashboard</h1>
<div class="meta">{html.escape(cfg['index_name'])} · as of {asof} · close {r['close']:,.0f} ({chg:+.2f}%) · breadth {r['breadth']*100:.0f}% · last washout {wash_txt}</div>
{stale_html}
<div class="tiles">{tiles}</div>
<h2>Top signs <span class="legend" style="margin-left:10px"><span style="background:{CALM}">Calm</span><span style="background:{WARM};color:#14213D">Warming</span><span style="background:{HOT};color:#fff">Near the top</span></span></h2>
<div class="cards">{''.join(cards)}</div>
<div class="sub" style="margin-top:8px">Solid border = counts in the top score (1, 2, 3, 5, 6, 7) · no border = must be true (9) · dashed = caution / context, not counted.</div>
<h2>Bottom signs <span class="sub">(green = on)</span></h2>
<div class="bots">{bots}</div>
<h2>Charts</h2>
{candle_chart(S)}
<div class="chart"><div class="lab">Index · last {len(C)} sessions (~1 year) · red = top zone, green = bottom zone · dates show when each zone began and ended (hover for any day)</div><div class="ztags">{zone_tags}</div>{ch_index}<div class="mtags">{month_tags}</div></div>
<div class="chart"><div class="lab">Breadth · last {len(C)} sessions: % of stocks above 21 EMA · lines at 15% (washout) and 30% (exit)</div>{ch_breadth}</div>
<div class="chart"><div class="lab">Top score (0–6) · last {len(C)} sessions</div>{ch_top}</div>
<div class="chart"><div class="lab">Bottom score (0–6) · last {len(C)} sessions</div>{ch_bot}</div>
<h2>Recent signal changes</h2>
<table>{log}</table>
{event_logs_html(S, cfg)}
{guide_html(cfg, S)}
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
    subject = f"Market dashboard {S.index[-1]:%d %b}: {status} · top {int(r['top_raw'])}/6{'' if r['near_high'] else ' (not near high)'} · bottom {int(r['bottom_score'])}/6"
    td = f'style="padding:8px 10px;border-bottom:1px solid {LINE};font-family:{FONT};font-size:14px;color:{TXT}"'
    rows = "".join(
        f'<tr><td {td}>{no}. {html.escape(name)}</td>'
        f'<td {td}><span style="background:{col};color:{TXT_ON.get(col, TXT)};padding:3px 9px;border-radius:4px;font-weight:600">{html.escape(val)}</span></td>'
        f'<td {td}><span style="color:{MUTED};font-size:12px">{html.escape(hint)}</span>{legend_html(no, small=True)}</td></tr>'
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
