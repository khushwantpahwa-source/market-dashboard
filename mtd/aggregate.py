"""Rebuild the macro's daily market totals ('Run Results') from stock-level data.

For each day, a stock QUALIFIES when its 50-day average traded value is
between Rs 2 crore and Rs 1,000 crore (settings in config.json; the macro's
'2L to 10Cr' measured in units of Rs 100). Over the qualifying
stocks we count:
  n_stocks      number of qualifying stocks
  vol_day_*     today's volume (shares / Rs crore)
  vol15_*, vol50_* sum of each stock's last 15 / 50 days of volume
  pp            pocket pivots: up day with volume above the highest down-day
                volume of the prior 10 days (O'Neil / Morales)
  rpp           reverse pocket pivots: down day with volume above the highest
                up-day volume of the prior 10 days
  n_mom         stocks closing above their own 21-day EMA (breadth)
"""
import pandas as pd

COLS = ["n_stocks", "vol_day_cnt", "vol_day_val", "vol15_cnt", "vol50_cnt",
        "vol15_val", "vol50_val", "pp", "rpp", "n_mom"]


def features(panel: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    u = cfg["universe"]
    p = panel[panel["series"].isin(u["series"])].sort_values(["symbol", "date"]).copy()
    g = p.groupby("symbol", sort=False)
    p["prev_close"] = g["close"].shift(1)
    p["up"] = p["close"] > p["prev_close"]
    p["down"] = p["close"] < p["prev_close"]
    p["ema21"] = g["close"].transform(lambda x: x.ewm(span=21, adjust=False).mean())
    p["value_rs"] = p["value_lakh"] * 1e5
    p["value_cr"] = p["value_lakh"] / 100
    w = u["avg_window_days"]
    p["avg_value"] = g["value_rs"].transform(lambda x: x.rolling(w, min_periods=w).mean())
    for n in (15, 50):
        p[f"vol{n}_cnt"] = g["volume"].transform(lambda x: x.rolling(n, min_periods=1).sum())
        p[f"vol{n}_val"] = g["value_cr"].transform(lambda x: x.rolling(n, min_periods=1).sum())
    lb = cfg["pivot_lookback_days"]
    p["down_vol"] = p["volume"].where(p["down"], 0)
    p["up_vol"] = p["volume"].where(p["up"], 0)
    # needs a full lookback window of prior days (no pivots on a stock's first days of data)
    p["max_down_vol"] = g["down_vol"].transform(lambda x: x.shift(1).rolling(lb, min_periods=lb).max())
    p["max_up_vol"] = g["up_vol"].transform(lambda x: x.shift(1).rolling(lb, min_periods=lb).max())
    p["pp"] = p["up"] & p["max_down_vol"].notna() & (p["volume"] > p["max_down_vol"])
    p["rpp"] = p["down"] & p["max_up_vol"].notna() & (p["volume"] > p["max_up_vol"])
    p["above21"] = p["close"] > p["ema21"]
    p["qualifies"] = p["avg_value"].between(u["min_avg_traded_value_rs"], u["max_avg_traded_value_rs"])
    return p


def daily_totals(panel: pd.DataFrame, cfg: dict, dates=None) -> pd.DataFrame:
    p = features(panel, cfg)
    q = p[p["qualifies"]]
    if dates is not None:
        q = q[q["date"].isin(pd.to_datetime(list(dates)))]
    agg = q.groupby("date").agg(
        n_stocks=("symbol", "count"),
        vol_day_cnt=("volume", "sum"), vol_day_val=("value_cr", "sum"),
        vol15_cnt=("vol15_cnt", "sum"), vol50_cnt=("vol50_cnt", "sum"),
        vol15_val=("vol15_val", "sum"), vol50_val=("vol50_val", "sum"),
        pp=("pp", "sum"), rpp=("rpp", "sum"), n_mom=("above21", "sum"))
    return agg[COLS]
