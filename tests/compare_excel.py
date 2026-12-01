"""Check the Python engine against the Excel Signals sheet (run locally with the workbook)."""
import sys, json, openpyxl, pandas as pd
sys.path.insert(0, '.')
from mtd.signals import compute
xl = sys.argv[1]
h = pd.read_csv('data/history.csv', parse_dates=['date']).set_index('date')
cfg = json.load(open('config.json'))
P = compute(h, cfg)
wb = openpyxl.load_workbook(xl, data_only=True); ws = wb['Signals']
rows = [[c.value for c in r] for r in ws.iter_rows(min_row=4, max_row=1813)]
E = pd.DataFrame(rows, columns=[c.value for c in ws[3]])
E = E[E['Date'].notna() & (E['Date'] != '')]; E.index = pd.to_datetime(E['Date'])
E = E[E['TOP SCORE (0–6)'] != ''].loc['2021-07-01':]
j = P.loc[E.index]
res = {
 'top score': (E['TOP SCORE (0–6)'].astype(float) == j['top_score']).mean(),
 'bottom score': (E['BOTTOM SCORE (0–6)'].astype(float) == j['bottom_score']).mean(),
 'exit rule': ((E['Exit rule on (1/0)'].astype(float) == 1) == j['exit_rule']).mean(),
 'buy confirmed': ((E['Buy confirmed (1/0)'].astype(float) == 1) == j['buy_confirmed']).mean(),
 'status': (E['Status'].fillna('') == j['status']).mean(),
}
for k, v in res.items(): print(f'{k:14s} match {v:.2%}')
bad = j[E['TOP SCORE (0–6)'].astype(float) != j['top_score']]
print(len(bad), 'top-score mismatches', list(bad.index[:5].date))
