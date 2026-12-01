"""Hand-checked example of the workbook's rules (sheet P1, columns L, Q-V, X, K, AH)."""
import sys, json, pandas as pd
sys.path.insert(0, '.')
from mtd.aggregate import features
cfg = json.load(open('config.json')); cfg['universe']['avg_window_days'] = 3; cfg['pivot_lookback_days'] = 3
#            d1     d2     d3     d4     d5     d6
opens  = [100,   101,    98,   101,   100,   101]
closes = [100,    99,   100,   100,   102,    99]
vols   = [10,     50,    40,    30,    60,    70]
d = pd.bdate_range('2026-01-05', periods=6)
panel = pd.DataFrame({'date': d, 'symbol': 'X', 'series': 'EQ', 'open': opens, 'close': closes,
                      'volume': [v * 100000 for v in vols], 'value_lakh': 0.0})
f = features(panel, cfg).set_index('date')
# value = volume x avg(open, close) / 1e7  -> d1: 1,000,000 x 100 / 1e7 = 10 crore
assert abs(f['value_cr'].iloc[0] - 10.0) < 1e-9
# fall volume (close<=open AND close<=prev): d2, d4 and d6 (99<=101, 99<=102)
assert list(f['fall_vol'] > 0) == [False, True, False, True, False, True]
# positive volume (close>open AND close>prev): d3 (100>98, 100>99), d5 (102>100, 102>100)
assert list(f['pos_vol'] > 0) == [False, False, True, False, True, False]
# PP d3: up vs open/prev, 40 > max fall of prior 3 (50)? no.  d5: up, 60 > max(50,30) -> PP
assert list(f['pp']) == [False, False, False, False, True, False], list(f['pp'])
# RPP d2: 99<101, 50 > max pos of prior (0) -> yes.  d4: 100<101, 30 > 40? no.  d6: 99<101, 70 > max(40,60) -> yes
assert list(f['rpp']) == [False, True, False, False, False, True], list(f['rpp'])
# universe: 3-day average value must be within Rs 2 Cr - 1,000 Cr
assert f['qualifies'].iloc[-1] and not f['qualifies'].iloc[0]
panel['volume'] = panel['volume'] * 1000          # ~Rs 10,000 Cr a day -> excluded
assert not features(panel, cfg)['qualifies'].any()
print('workbook-rule tests passed')
