"""Hand-checked example for pocket pivots, reverse pivots, breadth and the universe filter."""
import sys, json, pandas as pd
sys.path.insert(0, '.')
from mtd.aggregate import features
cfg = json.load(open('config.json')); cfg['universe']['avg_window_days'] = 3; cfg['pivot_lookback_days'] = 3
closes = [100, 99, 101, 100, 102, 98]
vols   = [10,  50,  40,  30,  60,  70]
d = pd.bdate_range('2026-01-05', periods=6)
panel = pd.DataFrame({'date': d, 'symbol': 'X', 'series': 'EQ', 'close': closes, 'volume': vols,
                      'value_lakh': [500.0] * 6})           # Rs 5 crore a day -> qualifies
f = features(panel, cfg).set_index('date')
# lookback 3 days; first 3 days have too little history -> no pivots
# day 4 (100, down, vol 30): prior up-day volume 40 -> not a reverse PP
# day 5 (102, up, vol 60): prior 3 days' down volumes 50, 30 -> 60 > 50 -> PP
# day 6 (98, down, vol 70): prior 3 days' up volumes 40, 60 -> 70 > 60 -> reverse PP
assert list(f['pp']) == [False, False, False, False, True, False], list(f['pp'])
assert list(f['rpp']) == [False, False, False, False, False, True], list(f['rpp'])
assert f['qualifies'].iloc[-1] and not f['qualifies'].iloc[0]
panel['value_lakh'] = 200000.0                                 # Rs 2,000 crore a day -> excluded
assert not features(panel, cfg)['qualifies'].any()
print('pivot / universe tests passed')
