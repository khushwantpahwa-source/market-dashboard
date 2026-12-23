"""Daily job: fetch NSE data -> rebuild totals -> compute signals -> publish page (and email).

Usage:
  python -m mtd.run                 normal daily run
  python -m mtd.run --no-fetch      rebuild the page from saved data only
  python -m mtd.run --backfill 220  (re)load ~220 trading days of stock history first
"""
import argparse
import datetime as dt
import json
import os
import smtplib
import sys
from email.mime.text import MIMEText
from pathlib import Path

import pandas as pd

from . import aggregate, nse, render, signals

ROOT = Path(__file__).resolve().parent.parent
HIST = ROOT / "data" / "history.csv"
PANEL = ROOT / "data" / "stocks.csv.gz"
VALID = ROOT / "data" / "validation.csv"
DOCS = ROOT / "docs"
KEEP_DAYS = 320          # trading days of stock data kept for EMAs and 50-day averages
MIN_PANEL_DAYS = 120     # below this, the job backfills first


def ist_today() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)).date()


def weekdays(start: dt.date, end: dt.date, weekends: bool = True):
    """Calendar days to try. Weekends are included because NSE occasionally trades on them
    (e.g. Muhurat sessions); a missing file is simply skipped."""
    d = start
    while d <= end:
        if weekends or d.weekday() < 5:
            yield d
        d += dt.timedelta(days=1)


def load_panel() -> pd.DataFrame:
    if PANEL.exists():
        return pd.read_csv(PANEL, parse_dates=["date"])
    return pd.DataFrame(columns=["date", "symbol", "series", "open", "close", "volume", "value_lakh"])



ARCHIVE = ROOT / "data" / "archive"


def archive_months(panel: pd.DataFrame):
    """Save each calendar month of stock-level data as data/archive/stocks_YYYY-MM.csv.gz.
    Past months are written once (or replaced if a rebuild brings more days); the latest month is refreshed every run. Nothing is ever deleted."""
    if panel.empty:
        return
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    months = panel["date"].dt.to_period("M")
    latest = months.max()
    for m, part in panel.groupby(months):
        f = ARCHIVE / f"stocks_{m}.csv.gz"
        fuller = False
        if f.exists() and m != latest:   # a rebuild may bring more days for a month saved earlier
            try:
                fuller = part["date"].nunique() > pd.read_csv(f, usecols=["date"])["date"].nunique()
            except Exception:
                fuller = True
        if m == latest or not f.exists() or fuller:
            part.sort_values(["date", "symbol", "series"]).to_csv(f, index=False, compression="gzip")

def fetch_days(sess, days, cfg, want_index=True, log=print):
    """Download bhavcopy (+ index) for each day; skip holidays."""
    frames, idx = [], {}
    for d in days:
        try:
            b = nse.bhavcopy(sess, d)
            if want_index:
                idx[pd.Timestamp(d)] = nse.index_ohlc(sess, d, cfg["index_name"])
            frames.append(b)
            log(f"  {d}: {len(b)} rows")
        except nse.Missing:
            log(f"  {d}: no file (holiday or not published yet)")
    return frames, idx


EXCEL = ROOT / "data" / "excel_history.csv"


def rebuild(sess, cfg, hist, start: dt.date, log=print):
    """Recompute the whole history from NSE files from `start`, independent of the Excel macro.
    The macro's own totals are kept in data/excel_history.csv for comparison."""
    if not EXCEL.exists():
        ex = hist[hist["source"] == "excel"][aggregate.COLS]
        ex.to_csv(EXCEL, float_format="%.6f")
    end = ist_today()
    frames, idx = [], {}
    days = list(weekdays(start, end))
    log(f"Rebuilding from NSE files: {len(days)} calendar days {start} -> {end}")
    for i, d in enumerate(days):
        try:
            b = nse.bhavcopy(sess, d)
            idx[pd.Timestamp(d)] = nse.index_ohlc(sess, d, cfg["index_name"])
            frames.append(b)
        except nse.Missing:
            pass
        except Exception as e:  # one bad day should not stop a long rebuild
            log(f"  {d}: skipped ({e})")
        if i % 50 == 0:
            log(f"  ...{d} ({len(frames)} trading days so far)")
    panel = pd.concat(frames, ignore_index=True).drop_duplicates(["date", "symbol", "series"], keep="last")
    tot = aggregate.daily_totals(panel, cfg)
    ix = pd.DataFrame(idx).T
    new = ix.join(tot)
    new = new[new["n_stocks"].notna() & (new["n_stocks"] > 0)]
    new["source"] = "computed"
    new.index.name = "date"
    old = hist[hist.index < new.index.min()][["open", "high", "low", "close"]].copy()
    old["source"] = "excel-index-only"
    pre = ix[ix.index < new.index.min()].copy()        # NSE index values during the warm-up period
    pre["source"] = "nse-index-only"
    out = pd.concat([old[old.index < (pre.index.min() if len(pre) else new.index.min())], pre, new]).sort_index()
    out = out[~out.index.duplicated(keep="last")]
    out.index.name = "date"
    log(f"Rebuilt {len(new)} days ({new.index.min():%d %b %Y} -> {new.index.max():%d %b %Y})")
    return out, panel


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--backfill", type=int, default=0)
    ap.add_argument("--rebuild-from", default="", help="YYYY-MM-DD: recompute all history from NSE files")
    a = ap.parse_args(argv)
    cfg = json.loads((ROOT / "config.json").read_text())
    hist = pd.read_csv(HIST, parse_dates=["date"]).set_index("date")
    panel = load_panel()
    meta = {"updated": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)).strftime("%d %b %Y %H:%M IST")}
    problems = []

    if not a.no_fetch:
        sess = nse.session()
        try:
            if a.rebuild_from:
                hist, panel = rebuild(sess, cfg, hist, dt.date.fromisoformat(a.rebuild_from))
                hist.to_csv(HIST, float_format="%.6f")
            # 1. Make sure enough stock history exists for 21 EMAs and 50-day averages.
            if len(panel) and "open" not in panel.columns:
                print("Stock file has no open prices (older version): reloading it.")
                panel = panel.iloc[0:0]
            n_have = panel["date"].nunique() if len(panel) else 0
            back = a.backfill or (0 if n_have >= MIN_PANEL_DAYS else 220)
            if back:
                end = hist.index.max().date()
                start = end - dt.timedelta(days=int(back * 1.45) + 10)
                print(f"Backfilling stock data {start} -> {end}")
                have = set(panel["date"].dt.date) if len(panel) else set()
                frames, _ = fetch_days(sess, [d for d in weekdays(start, end) if d not in have], cfg, want_index=False)
                if frames:
                    panel = pd.concat([panel] + frames, ignore_index=True)
            # 2. New days since the last row of history.
            start = hist.index.max().date() + dt.timedelta(days=1)
            print(f"Fetching {start} -> {ist_today()}")
            frames, idx = fetch_days(sess, list(weekdays(start, ist_today())), cfg)
            if frames:
                panel = pd.concat([panel] + frames, ignore_index=True)
            panel = panel.drop_duplicates(["date", "symbol", "series"], keep="last")
            if idx:
                new = pd.DataFrame(idx).T
                new["source"] = "computed"
                new.index.name = "date"
                hist = pd.concat([hist, new]).sort_index()
                hist = hist[~hist.index.duplicated(keep="last")]
            archive_months(panel)   # permanent monthly copies of every stock's daily data
            # keep the working stock file small
            keep = sorted(panel["date"].unique())[-KEEP_DAYS:]
            panel = panel[panel["date"].isin(keep)]
            panel.to_csv(PANEL, index=False, compression="gzip")
            hist.to_csv(HIST, float_format="%.6f")
        except Exception as e:  # keep publishing the last good page
            problems.append(f"Data update failed: {e}")
            print("ERROR:", e, file=sys.stderr)

    if len(panel) and "open" in panel.columns:
        try:
            # (Re)compute every computed day, so a change in config.json applies to all of them.
            pdates = set(panel["date"])
            safe = set(sorted(pdates)[120:])   # days with enough earlier data for 50-day averages and EMAs
            comp = [d for d in hist.index[hist["source"] == "computed"] if d in safe]
            if comp:
                tot = aggregate.daily_totals(panel, cfg, dates=comp)
                hist.loc[tot.index, aggregate.COLS] = tot[aggregate.COLS].values
                hist.to_csv(HIST, float_format="%.6f")
            # Compare rebuilt totals with the Excel macro's numbers on overlapping days.
            if EXCEL.exists():   # full rebuild done: compare every overlapping day
                ex = pd.read_csv(EXCEL, parse_dates=["date"]).set_index("date")
                comp = hist[hist["source"] == "computed"][aggregate.COLS]
                ov = comp.index.intersection(ex.index)
                if len(ov):
                    ex.loc[ov, aggregate.COLS].add_prefix("excel_").join(comp.loc[ov].add_prefix("rebuilt_")).to_csv(VALID)
            else:
                ex = hist[hist["source"] == "excel"]
                ov = sorted(d for d in pdates if d in ex.index)[60:]  # skip warm-up days
                if ov:
                    tot = aggregate.daily_totals(panel, cfg, dates=ov)
                    ex.loc[tot.index, aggregate.COLS].add_prefix("excel_").join(tot.add_prefix("rebuilt_")).to_csv(VALID)
        except Exception as e:
            problems.append(f"Recalculation failed: {e}")
            print("ERROR:", e, file=sys.stderr)

    if VALID.exists():
        v = pd.read_csv(VALID, parse_dates=["date"]).set_index("date")
        val = {
            "days": len(v),
            "breadth_pts": float(((v.rebuilt_n_mom / v.rebuilt_n_stocks) - (v.excel_n_mom / v.excel_n_stocks)).abs().mean() * 100),
            "n_stocks_pct": float(((v.rebuilt_n_stocks / v.excel_n_stocks) - 1).abs().mean() * 100),
        }
        # Decision-level check: signals from rebuilt totals vs signals from the macro's totals, same days.
        h_x, h_r = hist.copy(), hist.copy()
        h_x.loc[v.index, aggregate.COLS] = v[[f"excel_{c}" for c in aggregate.COLS]].values
        h_r.loc[v.index, aggregate.COLS] = v[[f"rebuilt_{c}" for c in aggregate.COLS]].values
        S_x, S_r = signals.compute(h_x, cfg), signals.compute(h_r, cfg)
        days = v.index[60:] if len(v) > 80 else v.index  # let 60-day windows fill with rebuilt data
        cmp = pd.DataFrame({
            "excel_top": S_x.loc[days, "top_score"], "rebuilt_top": S_r.loc[days, "top_score"],
            "excel_bottom": S_x.loc[days, "bottom_score"], "rebuilt_bottom": S_r.loc[days, "bottom_score"],
            "excel_exit": S_x.loc[days, "exit_rule"], "rebuilt_exit": S_r.loc[days, "exit_rule"],
            "excel_status": S_x.loc[days, "status"], "rebuilt_status": S_r.loc[days, "status"]})
        cmp.to_csv(ROOT / "data" / "validation_signals.csv")
        val.update({
            "sig_days": len(cmp),
            "top_match": float((cmp.excel_top == cmp.rebuilt_top).mean() * 100),
            "bottom_match": float((cmp.excel_bottom == cmp.rebuilt_bottom).mean() * 100),
            "exit_match": float((cmp.excel_exit == cmp.rebuilt_exit).mean() * 100),
            "status_match": float((cmp.excel_status == cmp.rebuilt_status).mean() * 100),
        })
        meta["validation"] = val
        print("Validation:", json.dumps({k: round(x, 2) if isinstance(x, float) else x for k, x in val.items()}))

    S = signals.compute(hist, cfg)
    last = S[S["breadth"].notna()].index[-1].date()
    if (ist_today() - last).days > 4:
        problems.append(f"Latest data is from {last:%d %b %Y}; NSE files could not be fetched since.")
    meta["stale"] = " ".join(problems)

    DOCS.mkdir(exist_ok=True)
    (DOCS / "index.html").write_text(render.page(S, cfg, meta), encoding="utf-8")
    cols = ["close", "breadth", "top_score", "bottom_score", "exit_rule", "buy_confirmed", "ema5_above_10", "status"]
    S[S["breadth"].notna()][cols].to_csv(ROOT / "data" / "signals.csv", float_format="%.4f")
    (DOCS / ".nojekyll").write_text("")
    A = render.audit_frame(S, 90)
    A["exit_rule"] = A["exit_rule"].map({True: "ON", False: ""})
    for c in ("n_stocks", "n_mom", "pp", "rpp", "top_score", "bottom_score"):
        A[c] = A[c].round().astype("Int64")
    A.columns = [h for _, h, _ in render.AUDIT_COLS]
    A.index.name = "Date"
    A.to_csv(DOCS / "recent_90_days.csv", float_format="%.4f")
    print("Page written. Latest:", last, S.loc[pd.Timestamp(last), "status"] or "no signal")

    user, pwd, to = (os.environ.get(k) for k in ("GMAIL_USER", "GMAIL_APP_PASSWORD", "MAIL_TO"))
    sent_file = ROOT / "data" / "last_email.json"
    sent = json.loads(sent_file.read_text()) if sent_file.exists() else {}
    today = ist_today().isoformat()
    new_day = str(last) != sent.get("data_date")
    warn_once = bool(meta["stale"]) and sent.get("sent_on") != today
    if user and pwd and to and (new_day or warn_once):
        subj, body = render.email(S, cfg, meta, os.environ.get("DASHBOARD_URL", ""))
        msg = MIMEText(body, "html", "utf-8")
        # Recipients are sent as Bcc: each person sees only the sender, never the others' addresses.
        rcpts = [x.strip() for x in to.replace(";", ",").split(",") if x.strip()]
        msg["Subject"], msg["From"], msg["To"] = subj, f"KP's Market Dashboard <{user}>", user
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
            s.login(user, pwd.replace(" ", ""))
            s.sendmail(user, rcpts, msg.as_string())
        sent_file.write_text(json.dumps({"data_date": str(last), "sent_on": today}))
        print("Email sent to", len(rcpts), "recipient(s)")


if __name__ == "__main__":
    main()
