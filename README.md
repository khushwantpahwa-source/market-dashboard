# Market Top & Bottom Dashboard

Every weekday morning GitHub runs this project for you:

1. Downloads NSE's end-of-day files (all stocks + index closes) for the previous trading day.
2. Rebuilds your macro's daily totals for stocks with a 50-day average traded value of ₹2 crore – ₹1,000 crore
   (your macro's "2L to 10Cr", which measures traded value in units of ₹100):
   breadth (% above 21 EMA), pocket pivots, reverse pocket pivots, volume ratios.
   The stock rules follow your `Stock_Model_VM_2L_to_10Cr.xlsb` (sheet P1): value = volume × average(open, close);
   pocket / reverse pivots judged against both the open and the previous close; 21 EMA seeded with a 21-day average.
3. Computes the tightened top score, bottom score, exit rule, BUY CONFIRMED and the 5/10 EMA reading:
   the same rules as `Market_Results_2L_to_10Cr_with_Signals_tightened.xlsx`.
4. Publishes the dashboard web page and, if set up, emails you a summary.

No Excel needed. Run once with **rebuild_from = 2020-06-01** and the whole history is recomputed from NSE's daily files;
your workbook's own totals are kept in `data/excel_history.csv` only to compare against.

## One-time setup (about 15 minutes)

1. **Create a GitHub account** at github.com if you don't have one.
2. **New repository** → name it e.g. `market-dashboard`.
   - *Public* lets the web page work on a free account (it only holds market data and signals).
   - *Private* needs GitHub Pro (about $4/month) for the web page; the email works either way.
3. **Upload the files**: on the empty repository page click *uploading an existing file*, drag in everything from this folder
   then *Commit changes*. The browser upload may skip the hidden `.github` folder: if the Actions tab shows no workflow,
   use *Add file → Create new file*, type the name `.github/workflows/daily.yml`, paste in that file's contents and commit.
4. **Turn on the web page**: Settings → Pages → *Source: GitHub Actions*.
5. **Allow the job to save data**: Settings → Actions → General → *Workflow permissions: Read and write* → Save.
6. **Email (optional)**: in your Google account create an *App password* (Security → 2-Step Verification → App passwords).
   Then in GitHub: Settings → Secrets and variables → Actions → *New repository secret*:
   - `GMAIL_USER` – the Gmail address that sends
   - `GMAIL_APP_PASSWORD` – the 16-character app password
   - `MAIL_TO` – where to send (comma-separate several)
   - Under the *Variables* tab add `DASHBOARD_URL` = your page address (shown in Settings → Pages) so the email links to it.
7. **First run**: Actions tab → *Daily market dashboard* → *Run workflow* → backfill `220` → Run.
   This loads ~10 months of stock data (takes 10–20 minutes), fills in the days since 25 Nov and publishes the page.

After that it runs by itself at 06:15 IST (retry 08:45 IST), Tuesday–Saturday.

## Check it matches your Excel macro

The first run (with backfill) re-creates about 160 past days that your macro already calculated, and compares:

- `data/validation.csv`: your macro's daily totals next to the rebuilt ones (stocks, breadth, pivots, volumes).
- `data/validation_signals.csv`: top score, bottom score, exit rule and status from each, day by day.

The page footer summarises both. **Pass marks:**

| Check | Pass |
|---|---|
| Stock count | within 3% on average |
| Breadth | within 2 points on average |
| Top score, bottom score, status | same on 95%+ of days |
| Exit rule | same on 97%+ of days |

If a check fails, a definition differs from your macro (for example which series are included, or how the 50-day
average is taken). Send the two CSV files to Claude to pin down the difference, then adjust `config.json`.

## Settings — `config.json`

| Setting | Meaning |
|---|---|
| `index_name` | Index as named in NSE's index file (default `Nifty Smallcap 100`) |
| `universe` | ₹2 crore – ₹1,000 crore 50-day average traded value (in rupees: 20000000 – 10000000000); `series` `["EQ"]` (add `"BE"` to include trade-to-trade stocks) |
| `top`, `bottom`, `exit_breadth` | The thresholds from the tightened model (same as the yellow cells in Excel) |

Edit the file on GitHub (pencil icon) and commit; the next run uses the new values.

## If something goes wrong

- **Red banner "Latest data is from …"**: NSE didn't serve its files to GitHub that morning (it occasionally blocks
  cloud servers). The job retries later and catches up all missed days on the next successful run.
- **Run failed**: Actions tab → open the run → read the red step's log.

## Files

- `mtd/nse.py` downloads NSE files · `mtd/aggregate.py` rebuilds the macro's totals · `mtd/signals.py` the top/bottom rules ·
  `mtd/render.py` page + email · `mtd/run.py` the daily job
- `data/history.csv` daily totals (Excel history + computed days) · `data/stocks.csv.gz` last ~320 days of stock data ·
  `data/signals.csv` daily scores and status
- `tests/` checks: `test_pivots.py` (pivot rules), `compare_excel.py` (signals match the workbook)

A guide for judgement, not a guarantee.
