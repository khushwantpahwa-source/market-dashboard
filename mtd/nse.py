"""Download NSE end-of-day files.

- Equity bhavcopy (all stocks):  sec_bhavdata_full_DDMMYYYY.csv
- Index closing values:          ind_close_all_DDMMYYYY.csv
Both are public NSE archive files, published after market close.
"""
import io
import time
import zipfile
import datetime as dt

import pandas as pd
import requests

BHAV_URL = "https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"
INDEX_URL = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv"
# Fallback: NSE's newer UDiFF-format bhavcopy (zipped CSV), used if the classic file is blocked
UDIFF_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
ALT_HOSTS = ("nsearchives.nseindia.com", "archives.nseindia.com")
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/csv,text/plain,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}


class Missing(Exception):
    """File not published for that date (holiday, weekend or not out yet)."""


class Blocked(RuntimeError):
    """NSE refused the download (HTTP 403). Usually temporary; the next run retries."""


def _warm(s: requests.Session):
    """Visit NSE pages so its servers set fresh cookies (helps when downloads get a 403)."""
    for u in ("https://www.nseindia.com/", "https://www.nseindia.com/all-reports"):
        try:
            s.get(u, timeout=15)
        except requests.RequestException:
            pass


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    _warm(s)
    return s


def _get_bytes(s: requests.Session, url: str, tries: int = 4) -> bytes:
    """Download a file. 404 = not published. 403 = blocked: refresh cookies, wait longer, try the other NSE host."""
    last, blocked = None, False
    urls = [url] + [url.replace(ALT_HOSTS[0], h) for h in ALT_HOSTS[1:] if ALT_HOSTS[0] in url]
    for u in urls:
        for i in range(tries):
            try:
                r = s.get(u, timeout=30)
                if r.status_code == 404:
                    raise Missing(url)
                if r.status_code == 200 and len(r.content) > 200:
                    head = r.content[:500].decode("utf-8", errors="replace")
                    if head.lstrip()[:1] == "<" or "<html" in head.lower():
                        raise Missing(url)   # NSE sometimes answers a missing date with a web page
                    return r.content
                last = f"HTTP {r.status_code}"
                if r.status_code == 403:
                    blocked = True
                    _warm(s)
                    time.sleep(10 * (i + 1))
                    continue
            except requests.RequestException as e:
                last = str(e)
            time.sleep(3 * (i + 1))
    if blocked:
        raise Blocked(f"NSE blocked the download of {url} ({last}); it will be retried at the next run")
    raise RuntimeError(f"Could not download {url}: {last}")


def _get(s: requests.Session, url: str, tries: int = 4) -> str:
    return _get_bytes(s, url, tries).decode("utf-8", errors="replace")


def _csv(txt: str, url: str, must_have: str) -> pd.DataFrame:
    """Parse an NSE CSV; anything that is not the expected file counts as 'not published'."""
    try:
        df = pd.read_csv(io.StringIO(txt), skipinitialspace=True)
    except Exception:
        raise Missing(url)
    if must_have.lower() not in [str(c).strip().lower() for c in df.columns]:
        raise Missing(url)
    return df

def _udiff(s: requests.Session, d: dt.date) -> pd.DataFrame:
    """Same data from NSE's UDiFF bhavcopy (zipped), mapped to the classic columns."""
    raw = _get_bytes(s, UDIFF_URL.format(d=d))
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            df = pd.read_csv(z.open(z.namelist()[0]))
    except Exception:
        raise Missing(UDIFF_URL.format(d=d))
    df.columns = [c.strip() for c in df.columns]
    if "TckrSymb" not in df.columns:
        raise Missing(UDIFF_URL.format(d=d))
    return pd.DataFrame({
        "SYMBOL": df["TckrSymb"], "SERIES": df["SctySrs"], "OPEN_PRICE": df["OpnPric"], "CLOSE_PRICE": df["ClsPric"],
        "TTL_TRD_QNTY": df["TtlTradgVol"], "TURNOVER_LACS": pd.to_numeric(df["TtlTrfVal"], errors="coerce") / 1e5})


def bhavcopy(s: requests.Session, d: dt.date) -> pd.DataFrame:
    try:
        txt = _get(s, BHAV_URL.format(d=d))
        df = _csv(txt, BHAV_URL.format(d=d), "SYMBOL")
    except Blocked:
        df = _udiff(s, d)          # classic file blocked: try the UDiFF version before giving up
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
