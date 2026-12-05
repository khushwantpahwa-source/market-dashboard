"""Download NSE end-of-day files.

- Equity bhavcopy (all stocks):  sec_bhavdata_full_DDMMYYYY.csv
- Index closing values:          ind_close_all_DDMMYYYY.csv
Both are public NSE archive files, published after market close.
"""
import io
import time
import datetime as dt

import pandas as pd
import requests

BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"
INDEX_URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


class Missing(Exception):
    """File not published for that date (holiday, weekend or not out yet)."""


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    try:  # NSE sets cookies on the home page; archives usually work without, but this helps.
        s.get("https://www.nseindia.com/", timeout=15)
    except requests.RequestException:
        pass
    return s


def _get(s: requests.Session, url: str, tries: int = 4) -> str:
    last = None
    for i in range(tries):
        try:
            r = s.get(url, timeout=30)
            if r.status_code == 404:
                raise Missing(url)
            if r.status_code == 200 and len(r.content) > 200:
                txt = r.content.decode("utf-8", errors="replace")
                if txt.lstrip()[:1] == "<" or "<html" in txt[:500].lower():
                    raise Missing(url)   # NSE sometimes answers a missing date with a web page, not a 404
                return txt
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = str(e)
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"Could not download {url}: {last}")



def _csv(txt: str, url: str, must_have: str) -> pd.DataFrame:
    """Parse an NSE CSV; anything that is not the expected file counts as 'not published'."""
    try:
        df = pd.read_csv(io.StringIO(txt), skipinitialspace=True)
    except Exception:
        raise Missing(url)
    if must_have.lower() not in [str(c).strip().lower() for c in df.columns]:
        raise Missing(url)
    return df

def bhavcopy(s: requests.Session, d: dt.date) -> pd.DataFrame:
    txt = _get(s, BHAV_URL.format(d=d))
    df = _csv(txt, BHAV_URL.format(d=d), "SYMBOL")
    df.columns = [c.strip().upper() for c in df.columns]
    for c in ("SYMBOL", "SERIES"):
        df[c] = df[c].astype(str).str.strip()
    out = pd.DataFrame({
        "date": pd.Timestamp(d),
        "symbol": df["SYMBOL"],
        "series": df["SERIES"],
        "open": pd.to_numeric(df["OPEN_PRICE"], errors="coerce"),
        "close": pd.to_numeric(df["CLOSE_PRICE"], errors="coerce"),
        "volume": pd.to_numeric(df["TTL_TRD_QNTY"], errors="coerce"),
        "value_lakh": pd.to_numeric(df["TURNOVER_LACS"], errors="coerce"),
    })
    return out.dropna(subset=["close", "volume"])


def index_ohlc(s: requests.Session, d: dt.date, name: str) -> dict:
    txt = _get(s, INDEX_URL.format(d=d))
    df = _csv(txt, INDEX_URL.format(d=d), "Index Name")
    df.columns = [c.strip() for c in df.columns]
    row = df[df["Index Name"].astype(str).str.strip().str.lower() == name.lower()]
    if row.empty:
        raise RuntimeError(f"Index '{name}' not found in {INDEX_URL.format(d=d)}")
    r = row.iloc[0]
    num = lambda k: float(str(r[k]).replace(",", ""))
    return {"open": num("Open Index Value"), "high": num("High Index Value"),
            "low": num("Low Index Value"), "close": num("Closing Index Value")}
