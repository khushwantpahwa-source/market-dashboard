"""Top / bottom signal engine.

Reproduces the 'Signals' sheet of Market_Results_2L_to_10Cr_with_Signals_tightened.xlsx
from the daily market totals in data/history.csv.
"""
import numpy as np
import pandas as pd


def _w(series, n, fn):
    """Rolling window over the last n rows (including today), skipping blanks like Excel MIN/MAX/SUM."""
    r = series.rolling(n, min_periods=1)
    return getattr(r, fn)()


def derive(h: pd.DataFrame) -> pd.DataFrame:
    """Market-level metrics (the Summary sheet columns) from daily totals."""
    d = pd.DataFrame(index=h.index)
    c = h["close"].astype(float)
    d["close"] = c
    d["ret"] = c / c.shift(1) - 1                                   # Summary F
    ema21 = c.ewm(span=21, adjust=False).mean()                     # Summary T
    ema50 = c.ewm(span=50, adjust=False).mean()                     # Summary U
    d["vs21"] = (c - ema21) / ema21                                  # Summary V
    d["vs50"] = (c - ema50) / ema50                                  # Summary W
    d["ema5"] = c.ewm(span=5, adjust=False).mean()
    d["ema10"] = c.ewm(span=10, adjust=False).mean()
    low = h["low"].astype(float)
    d["run125"] = c / low.shift(1).rolling(125, min_periods=1).min() - 1   # Summary L
    has = h["n_stocks"].notna()
    n = h["n_stocks"].astype(float)
    d["vol_vs50"] = (h["vol_day_cnt"] / (h["vol50_cnt"] / 50)).where(has)   # Summary Z
    d["pp5"] = (h["pp"].rolling(5).sum() / n.rolling(5).mean()).where(has)  # Summary AE
    d["rpp5"] = (h["rpp"].rolling(5).sum() / n.rolling(5).mean()).where(has)  # Summary AG
    d["breadth"] = (h["n_mom"] / n).where(has)                       # Summary AJ
    d["net_pp"] = d["pp5"] - d["rpp5"]
    for c in ("n_stocks", "n_mom", "pp", "rpp", "source"):   # raw daily totals, for the audit table
        if c in h.columns:
            d[c] = h[c]
    return d


def compute(h: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    d = derive(h)
    T, B = cfg["top"], cfg["bottom"]
    c, br, rpp5 = d["close"], d["breadth"], d["rpp5"]
    has = br.notna()

    churn = ((d["vol_vs50"] > T["churn_volume_min"]) & (d["ret"].abs() < T["churn_move_max"])).astype(int).where(has)
    panic = ((d["vol_vs50"] > B["panic_volume_min"]) & (d["ret"] < -B["panic_move"])).astype(int).where(has)
    # Washout for the late-cycle clock: breadth below 15% on N trading days in a row (default 2),
    # so a one-day dip does not restart the clock. The date recorded is the last such day.
    n_wash = int(B.get("washout_min_days", 1))
    below = (has & (br < B["washout_breadth"])).astype(int)
    is_wash = below.rolling(n_wash, min_periods=n_wash).sum() >= n_wash
    d["washout_day"] = is_wash
    wash_date = pd.Series(np.where(is_wash, d.index, pd.NaT), index=d.index)
    wash_date = pd.to_datetime(wash_date).ffill()
    d["last_washout"] = wash_date
    d["pct_from_60d_high"] = c / _w(c, 60, "max") - 1
    d["range15"] = _w(c, 15, "max") / _w(c, 15, "min") - 1
    d["churn_days20"] = _w(churn, 20, "sum")
    d["churn_day"] = churn == 1
    d["breadth_peak60"] = _w(br, 60, "max")
    days_since = (pd.to_datetime(d.index) - wash_date).dt.days
    d["days_since_washout"] = days_since

    t = pd.DataFrame(index=d.index)
    t["T1_big_run"] = d["run125"] > T["big_run_min"]
    t["T2_stall"] = d["range15"] < T["stall_range_max"]
    t["T3_churn"] = d["churn_days20"] >= T["churn_days_min"]
    t["T4_divergence"] = br < d["breadth_peak60"] - T["divergence_points"]
    t["T5_sellers"] = rpp5 > T["sellers_rpp_min"]
    t["T6_late_cycle"] = wash_date.isna() | (days_since > T["late_cycle_days"])
    near = d["pct_from_60d_high"] > -T["near_high_pct"]
    d["near_high"] = near
    d["top_raw"] = t.astype(int).sum(axis=1).where(has)   # factors on, ignoring the near-high gate
    d["top_score"] = t.astype(int).sum(axis=1).where(near, 0).where(has)

    b = pd.DataFrame(index=d.index)
    b["B1_washout"] = _w(br, 10, "min") < B["washout_breadth"]
    b["B2_capitulation"] = _w(rpp5, 10, "max") > B["capitulation_rpp"]
    b["B3_oversold"] = _w(d["vs21"], 10, "min") < -B["oversold_vs_21ema"]
    b["B4_depth"] = c / _w(c, 125, "max") - 1 < -B["depth_vs_125d_high"]
    b["B5_panic"] = _w(panic, 10, "max") == 1
    b["B6_fading"] = rpp5 < B["sellers_fading_ratio"] * _w(rpp5, 10, "max")
    d["bottom_score"] = b.astype(int).sum(axis=1).where(has)

    d["exit_rule"] = (has & (br < cfg["exit_breadth"]) & (d["net_pp"] < 0))
    d["buy_confirmed"] = (has & (_w(d["bottom_score"], 15, "max") >= B["zone_score"])
                          & (d["vs21"] > 0) & (d["vs21"].shift(1) <= 0))
    d["ema5_above_10"] = d["ema5"] > d["ema10"]
    d["ema_cross"] = np.where(d["ema5_above_10"] & ~d["ema5_above_10"].shift(1, fill_value=False), 1,
                              np.where(~d["ema5_above_10"] & d["ema5_above_10"].shift(1, fill_value=True), -1, 0))

    status = np.where(d["buy_confirmed"], "BUY CONFIRMED",
             np.where(d["top_score"] >= T["zone_score"], "TOP ZONE",
             np.where(d["bottom_score"] >= B["zone_score"], "BOTTOM ZONE",
             np.where(d["exit_rule"], "EXIT RULE ON", ""))))
    d["status"] = np.where(has, status, "")
    return pd.concat([d, t, b], axis=1)
