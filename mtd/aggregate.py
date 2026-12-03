"""Rebuild the macro's daily market totals ('Run Results') from stock-level data.

Follows the formulas of Stock_Model_VM_2L_to_10Cr.xlsb, sheet P1, for each stock:
  value (Rs Cr)  = volume x average(open, close) / 1e7                      (col L)
  qualifies      = 50-day average value between 2 and 1,000 crore, and the
                   stock traded on each of those 50 days                     (col X)
  fall volume    = volume if close <= open AND close <= previous close      (col Q)
  pocket pivot   = (close > open OR close > previous close) AND
                   volume > highest fall volume of the prior 10 days         (col S)
  positive vol.  = volume if close > open AND close > previous close        (col T)
  reverse pivot  = (close < open OR close < previous close) AND
                   volume > highest positive volume of the prior 10 days     (col V)
  21 EMA         = starts at the average of the first 21 closes, then
                   EMA with factor 2/22                                     (col K)
  momentum       = close > 21 EMA                                            (col AH)
Totals are summed over qualifying stocks for each day (cols X..AF, AH).
"""
import numpy as np
import pandas as pd

COLS = ["n_stocks", "vol_day_cnt", "vol_day_val", "vol15_cnt", "vol50_cnt",
        "vol15_val", "vol50_val", "pp", "rpp", "n_mom"]


def _ema_sma_seed(x: pd.Series, n: int = 21) -> pd.Series:
    v = x.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    if len(v) >= n:
        k = 2 / (n + 1)
        out[n - 1] = v[:n].mean()
        for i in range(n, len(v)):
            out[i] = v[i] * k + out[i - 1] * (1 - k)
    return pd.Series(out, index=x.index)



def excluded_symbols(cfg: dict) -> set:
    """Symbols never counted: data/exclude_symbols.txt (one per line, # = comment)."""
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / cfg.get("exclude_file", "data/exclude_symbols.txt")
    if not f.exists():
        return set()
    return {ln.split("#")[0].strip().upper() for ln in f.read_text().splitlines()} - {""}


def features(panel: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    u = cfg["universe"]
    p = panel[panel["series"].isin(u["series"]) & ~panel["symbol"].isin(excluded_symbols(cfg))]
    p = p.sort_values(["symbol", "date"]).copy()
    if "open" not in p.columns:
        raise RuntimeError("stock data has no open prices; run the workflow once with backfill 220")
    g = p.groupby("symbol", sort=False)
    prev = g["close"].shift(1)
    o, c, vol = p["open"], p["close"], p["volume"]
    p["value_cr"] = vol * (o + c) / 2 / 1e7
    w = u["avg_window_days"]
    p["avg_value_rs"] = g["value_cr"].transform(lambda x: x.rolling(w, min_periods=w).sum()) / w * 1e7
    p["min_vol"] = g["volume"].transform(lambda x: x.rolling(w, min_periods=w).min())
    for n in (15, 50):
        p[f"vol{n}_cnt"] = g["volume"].transform(lambda x: x.rolling(n, min_periods=1).sum())
        p[f"vol{n}_val"] = g["value_cr"].transform(lambda x: x.rolling(n, min_periods=1).sum())
    lb = cfg["pivot_lookback_days"]
    p["fall_vol"] = vol.where((c <= o) & (c <= prev), 0)
    p["pos_vol"] = vol.where((c > o) & (c > prev), 0)
    p["max_fall"] = p.groupby("symbol", sort=False)["fall_vol"].transform(lambda x: x.shift(1).rolling(lb, min_periods=1).max())
    p["max_pos"] = p.groupby("symbol", sort=False)["pos_vol"].transform(lambda x: x.shift(1).rolling(lb, min_periods=1).max())
    has_prev = prev.notna()
    p["pp"] = has_prev & ((c > o) | (c > prev)) & (vol > p["max_fall"].fillna(0))
    p["rpp"] = has_prev & ((c < o) | (c < prev)) & (vol > p["max_pos"].fillna(0))
    p["ema21"] = g["close"].transform(_ema_sma_seed)
    p["above21"] = c > p["ema21"]
    p["qualifies"] = (p["avg_value_rs"].between(u["min_avg_traded_value_rs"], u["max_avg_traded_value_rs"])
                      & (p["min_vol"] > 0))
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
