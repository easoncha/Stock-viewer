"""合理區間：近四季 EPS × 過去 24 個月本益比（第 10 百分位／中位數／第 90 百分位）。
台股用 FinMind 的每日本益比（TaiwanStockPER）；美股用 Yahoo 的季度 EPS 自己算每日本益比。
fair_overrides.json 裡的代號（例如 NVDA、聯發科）值是字串時固定顯示「不適用」；是物件時用手動指定的 low／high。"""
import json
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta

import pandas as pd
import yfinance as yf

MONTHS = 24
METHOD = f"近四季 EPS × 過去 {MONTHS} 個月本益比（第 10 百分位／中位數／第 90 百分位）"


def _pct(s, q):
    return float(s.quantile(q))


def _band(pe, eps):
    pe = pe[(pe > 0) & (pe < 1000)].dropna()
    if len(pe) < 120 or not eps or eps <= 0:  # 資料少於約半年、或虧損，不算
        return None
    lo, mid, hi = _pct(pe, .10), _pct(pe, .50), _pct(pe, .90)
    return {"low": round(eps * lo, 2), "mid": round(eps * mid, 2), "high": round(eps * hi, 2),
            "note": f"過去 {MONTHS} 個月本益比 {lo:.1f}–{hi:.1f} 倍（中位 {mid:.1f}）× 近四季 EPS {eps:.2f}"}


def tw_band(sym, start):
    code = sym.split(".")[0]
    q = urllib.parse.urlencode({"dataset": "TaiwanStockPER", "data_id": code, "start_date": start})
    req = urllib.request.Request("https://api.finmindtrade.com/api/v4/data?" + q, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.loads(r.read().decode("utf-8")).get("data", [])
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df["PER"] = pd.to_numeric(df["PER"], errors="coerce")
    return df["PER"]


def us_band(sym, closes, start):
    """closes: {日期字串: 收盤}；用 Yahoo 公布的每季 EPS 算每日的近四季 EPS 與本益比"""
    ed = yf.Ticker(sym).get_earnings_dates(limit=24)
    if ed is None or ed.empty or "Reported EPS" not in ed.columns:
        return None, None
    e = ed["Reported EPS"].dropna()
    e.index = pd.to_datetime(e.index).tz_localize(None).normalize()
    e = e.sort_index()
    ttm = e.rolling(4).sum().dropna()
    if ttm.empty:
        return None, None
    px = pd.Series(closes)
    px.index = pd.to_datetime(px.index)
    px = px[px.index >= pd.Timestamp(start)]
    eps_daily = ttm.reindex(px.index.union(ttm.index)).ffill().reindex(px.index)
    pe = (px / eps_daily).dropna()
    return pe, float(ttm.iloc[-1])


def compute(records, overrides):
    """records: [(代號, 日 K 資料)]"""
    start = (date.today() - timedelta(days=int(MONTHS * 30.44))).isoformat()
    items = {}
    for sym, daily in records:
        if sym in overrides:
            o = overrides[sym]  # 字串＝不適用的原因；物件＝手動指定的區間
            items[sym] = o if isinstance(o, dict) else {"low": None, "mid": None, "high": None, "note": o}
            continue
        try:
            closes = {t: c for t, c in zip(daily["t"], daily["c"]) if c is not None}
            last = list(closes.values())[-1]
            if sym.endswith((".TW", ".TWO")):
                pe = tw_band(sym, start)
                if pe is None or pe.dropna().empty:
                    continue
                cur = pe.dropna().iloc[-1]
                eps = last / cur if cur and cur > 0 else None   # 近四季 EPS ＝ 股價 ÷ 本益比
            else:
                pe, eps = us_band(sym, closes, start)
                if pe is None:
                    continue
            band = _band(pe, eps)
            if band:
                items[sym] = band
                print(f"  合理區間 {sym:<10} {band['low']}–{band['high']}（中 {band['mid']}）  {band['note']}")
            else:
                print(f"  合理區間 {sym:<10} 資料不足或虧損，略過")
        except Exception as e:
            print(f"  合理區間 {sym} 計算失敗：{e}", file=sys.stderr)
    return {"asof": date.today().isoformat(), "method": METHOD, "items": items}
