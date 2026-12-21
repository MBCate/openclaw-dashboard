#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build a-shares.json from Yahoo Finance chart API (fallback when EM/Sina unreachable).

2026-12-21: AkShare (EM push2) -> 502/SSL, push2his timeouts. Yahoo chart API works.
Sectors / breadth / southbound are kept from previous snapshot with explicit stale note.
Usage: python3 scripts/build_noon_yahoo.py [noon|close]
"""
import json, os, sys, time
from datetime import datetime, timezone
import requests

BASE = '/home/magicbluecate/projects/openclaw-dashboard/data'
PATH = os.path.join(BASE, 'a-shares.json')
mode = sys.argv[1] if len(sys.argv) > 1 else 'noon'

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})

SYMBOLS = [
    ('000001.SS', '上证指数', '000001'),
    ('399001.SZ', '深证成指', '399001'),
    ('399006.SZ', '创业板指', '399006'),
    ('000300.SS', '沪深300', '000300'),
    ('000016.SS', '上证50', '000016'),
    ('000905.SS', '中证500', '000905'),
    ('000688.SS', '科创50', '000688'),
    ('000852.SS', '中证1000', '000852'),
    ('^HSI', '恒生指数', 'HSI'),
]


def r2(x):
    try:
        return round(float(x), 2)
    except Exception:
        return None


def yahoo(sym):
    for i in range(4):
        try:
            r = S.get(f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}',
                      params={'interval': '1d', 'range': '10d'}, timeout=20)
            if r.status_code == 200:
                res = r.json()['chart']['result']
                if res:
                    return res[0]
        except Exception:
            pass
        time.sleep(2 + i)
    return None


indices, hang_seng, errors = {}, {}, []
bar_date = None
for sym, name, code in SYMBOLS:
    d = yahoo(sym)
    if not d:
        errors.append(f'{name}: yahoo fail')
        continue
    meta = d.get('meta', {})
    ts = d.get('timestamp') or []
    q = d['indicators']['quote'][0]
    closes = [c for c in q.get('close', []) if c is not None]
    if not closes or not ts:
        errors.append(f'{name}: insufficient data')
        continue
    last_date = datetime.utcfromtimestamp(ts[-1]).strftime('%Y-%m-%d')
    price = meta.get('regularMarketPrice') or closes[-1]
    prev = meta.get('chartPreviousClose')
    if len(closes) >= 2:
        prev = closes[-2]
    elif prev is None:
        prev = closes[-1]
    change = price - prev
    pct = change / prev * 100 if prev else 0
    rec = {
        'code': code,
        'price': r2(price),
        'prev_close': r2(prev),
        'change': r2(change),
        'change_pct': r2(pct),
        'quote_time': datetime.utcfromtimestamp(meta.get('regularMarketTime') or ts[-1]).strftime('%Y-%m-%d %H:%M'),
    }
    if name == '恒生指数':
        hang_seng = {'name': name, **{k: v for k, v in rec.items() if k != 'code'}}
    else:
        bar_date = bar_date or last_date
        indices[name] = rec

if not indices:
    raise SystemExit('FATAL: no index data from yahoo')

old = {}
try:
    old = json.load(open(PATH, encoding='utf-8'))
except Exception:
    pass

stale_date = old.get('date', '?')
sectors = old.get('sectors') or {'top5': [], 'bottom5': []}
breadth = dict(old.get('breadth') or {})
if breadth:
    breadth['stale_from'] = stale_date
northbound = {'date': bar_date, 'net': None, 'items': [],
              'note': '北向资金自 2024-08 起停止实时披露净流入, 无可用数据'}

idx_txt = ', '.join(f'{n} {v["price"]:.2f} ({v["change_pct"]:+.2f}%)' for n, v in indices.items())
hsi_txt = f'恒指 {hang_seng.get("price")} ({hang_seng.get("change_pct"):+.2f}%)' if hang_seng else ''
note = (f'{bar_date} A股{"午盘" if mode == "noon" else "收盘"}。{idx_txt}。{hsi_txt}。'
        f'北向资金自 2024-08 停止实时披露。板块/涨跌家数沿用 {stale_date} 快照 '
        f'(EM clist 502 不可用)。数据源: Yahoo Finance chart API (AkShare/EM 不可用)。')
if errors:
    note += ' 异常: ' + '; '.join(errors)

out = dict(old)
out.update({
    'date': bar_date or datetime.now(timezone.utc).strftime('%Y-%m-%d'),
    'time': mode,
    'fetched_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'updated_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'indices': indices,
    'indices_list': [{'name': n, **v} for n, v in indices.items()],
    'hang_seng': hang_seng,
    'sectors': sectors,
    'sectors_top5': sectors.get('top5', []),
    'sectors_bottom5': sectors.get('bottom5', []),
    'northbound': northbound,
    'northbound_fallback': True,
    'breadth': breadth,
    'note': note,
    'source': 'Yahoo Finance chart API',
})
with open(PATH, 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print('a-shares.json written', out['date'], out['time'])
print(note)
