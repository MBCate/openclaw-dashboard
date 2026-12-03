#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Close snapshot via Yahoo Finance chart API (fallback when EM/AkShare unreachable).

2026-12-02: push2/push2his + akshare + tencent/sina all unreachable (proxy egress
reset); Yahoo worked at noon. Uses 1m bars for today (opens/closes at 01:30Z =
09:30 CST), falls back to daily bars. Sectors/breadth kept from previous snapshot.

Usage: python3 -u scripts/build_close_yahoo_simple.py [close|noon]
"""
import json, os, sys
from datetime import datetime, timezone, timedelta

import requests

CST = timezone(timedelta(hours=8))  # A-share / HK local time
BASE = '/home/magicbluecate/projects/openclaw-dashboard/data'
PATH = os.path.join(BASE, 'a-shares.json')
mode = sys.argv[1] if len(sys.argv) > 1 else 'close'

S = requests.Session()
S.headers.update({'User-Agent': 'Mozilla/5.0'})

IDX = [
    (('000001.SS', '^SSEC'), '上证指数', '000001'),
    (('399001.SZ',), '深证成指', '399001'),
    (('399006.SZ',), '创业板指', '399006'),
    (('000300.SS',), '沪深300', '000300'),
    (('000016.SS',), '上证50', '000016'),
    (('000905.SS',), '中证500', '000905'),
    (('000688.SS',), '科创50', '000688'),
    (('000852.SS',), '中证1000', '000852'),
]
HSI = ('^HSI', '恒生指数')


def r2(x):
    try:
        return round(float(x), 2)
    except Exception:
        return None


def yahoo(sym):
    """Return (bar_date 'YYYY-MM-DD', dict) for latest completed/current bar."""
    for rng, iv in (('5d', '1m'), ('1mo', '1d')):
        try:
            r = S.get(f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}',
                      params={'range': rng, 'interval': iv, 'includePrePost': 'false'},
                      timeout=15)
            j = r.json()['chart']['result'][0]
            ts = j['timestamp']
            q = j['indicators']['quote'][0]
            meta = j.get('meta') or {}
            prev = meta.get('previousClose') or meta.get('chartPreviousClose')
            n = len(ts)
            close = open_ = high = low = None
            for i in range(n - 1, -1, -1):
                if q['close'][i] is not None:
                    close = q['close'][i]
                    open_ = q['open'][i]
                    high = q['high'][i]
                    low = q['low'][i]
                    last = i
                    break
            else:
                continue
            if open_ is None:  # clean per-session open from first non-null bar
                for k in range(last, -1, -1):
                    if q['open'][k] is not None:
                        open_ = q['open'][k]
                        break
            d = datetime.fromtimestamp(ts[last], tz=CST)
            bar_date = d.strftime('%Y-%m-%d')
            # rolling extrema for the session
            hi = lo = close
            k = last
            while k >= 0:
                dk = datetime.fromtimestamp(ts[k], tz=CST)
                if dk.strftime('%Y-%m-%d') != bar_date:
                    break
                if q['high'][k] is not None:
                    hi = max(hi, q['high'][k])
                if q['low'][k] is not None:
                    lo = min(lo, q['low'][k])
                if q['open'][k] is not None:
                    open_ = q['open'][k]
                k -= 1
            if prev and close and abs(close / prev - 1) > 0.12:
                alt = meta.get('chartPreviousClose')
                if alt and abs(close / alt - 1) <= 0.12:
                    prev = alt
            return bar_date, {'price': r2(close), 'prev_close': r2(prev), 'open': r2(open_),
                              'high': r2(hi), 'low': r2(lo),
                              'quote_time': datetime.fromtimestamp(ts[last], tz=CST).strftime('%Y-%m-%d %H:%M')}
        except Exception:
            continue
    return None, None


errors = []
indices = {}
bar_date = None
for syms, name, code in IDX:
    got = None
    for sym in syms:
        bd, row = yahoo(sym)
        if row and row.get('price') is not None:
            got = (bd, row)
            break
    if not got:
        errors.append(f'{name}: yahoo fail')
        continue
    bd, row = got
    bar_date = bd or bar_date
    pc = row['prev_close']
    chg = round(row['price'] - pc, 2) if pc else None
    pct = round((row['price'] / pc - 1) * 100, 2) if pc else None
    indices[name] = {'code': code, 'price': row['price'], 'prev_close': pc,
                     'change': chg, 'change_pct': pct, 'open': row['open'],
                     'high': row['high'], 'low': row['low'], 'quote_time': row['quote_time']}

if not indices:
    raise SystemExit('FATAL: no index data')

hang_seng = {}
bdh, rowh = yahoo(HSI[0])
if rowh:
    pc = rowh['prev_close']
    hang_seng = {'name': HSI[1], 'price': rowh['price'], 'prev_close': pc,
                 'change': round(rowh['price'] - pc, 2) if pc else None,
                 'change_pct': round((rowh['price'] / pc - 1) * 100, 2) if pc else None,
                 'open': rowh['open'], 'high': rowh['high'], 'low': rowh['low']}

old = {}
try:
    old = json.load(open(PATH, encoding='utf-8'))
except Exception:
    pass

sectors = old.get('sectors') or {'top5': [], 'bottom5': []}
breadth = dict(old.get('breadth') or {})
if breadth:
    breadth['stale_from'] = old.get('date')

idx_txt = ', '.join(f'{n} {v["price"]:.2f} ({v["change_pct"]:+.2f}%)'
                    for n, v in indices.items() if v.get('price') is not None)
stale = f'板块/涨跌家数沿用 {old.get("date", "?")} 快照 (EM clist 不可用)'
note = (f'{bar_date} A股{"收盘" if mode == "close" else "午盘"}。{idx_txt}。'
        f'{"恒指 %.2f (%+.2f%%)。" % (hang_seng["price"], hang_seng["change_pct"]) if hang_seng else ""}'
        f'北向资金自 2024-08 停止实时披露。{stale}。数据源: Yahoo Finance chart API。')
if errors:
    note += ' 异常: ' + '; '.join(errors)

out = dict(old)
out.update({
    'date': bar_date,
    'time': mode,
    'fetched_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'updated_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
    'indices': indices,
    'indices_list': [{'name': n, **v} for n, v in indices.items()],
    'hang_seng': hang_seng,
    'sectors': sectors,
    'sectors_top5': sectors.get('top5', []),
    'sectors_bottom5': sectors.get('bottom5', []),
    'northbound': {'date': bar_date, 'net': None, 'items': [],
                   'note': '北向资金自 2024-08 起停止实时披露净流入'},
    'northbound_fallback': True,
    'breadth': breadth,
    'note': note,
    'source': 'Yahoo Finance',
})

with open(PATH, 'w', encoding='utf-8') as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print('a-shares.json written', out['date'], out['time'])
print(note)
