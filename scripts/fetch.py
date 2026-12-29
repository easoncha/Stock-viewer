"""抓 watchlist.json 裡每一檔的日 K（上市至今）與 60 分 K（近 60 天），存成 site/data/*.json。
由 GitHub Actions 定時執行；本機也可以跑：python scripts/fetch.py"""
import json
import math
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data"


def fname(sym):
    return re.sub(r"[^A-Za-z0-9._-]", "_", sym) + ".json"


def pack(df, intraday=False):
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if intraday:
        t = [int(x.timestamp()) for x in df.index]
    else:
        t = [x.strftime("%Y-%m-%d") for x in df.index]

    def r(col, nd):
        return [None if (v is None or (isinstance(v, float) and math.isnan(v))) else round(float(v), nd)
                for v in df[col]]
    return {"t": t, "o": r("Open", 4), "h": r("High", 4), "l": r("Low", 4), "c": r("Close", 4),
            "v": [0 if (v is None or (isinstance(v, float) and math.isnan(v))) else int(v) for v in df["Volume"]]}


def fetch(sym, tries=3):
    for i in range(tries):
        try:
            tk = yf.Ticker(sym)
            d = tk.history(period="max", interval="1d", auto_adjust=False)
            if d.empty:
                raise RuntimeError("no daily data")
            h = tk.history(period="60d", interval="60m", auto_adjust=False)
            return d, h
        except Exception as e:  # 網路不穩就重試
            print(f"  {sym} 第 {i + 1} 次失敗：{e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None, None


def main():
    wl = json.loads((ROOT / "watchlist.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    index, failed = [], []
    for g in wl["groups"]:
        for sym, name in g["items"]:
            print(sym, name)
            d, h = fetch(sym)
            if d is None:
                failed.append(sym)
                continue
            rec = {"symbol": sym, "name": name, "daily": pack(d),
                   "hourly": pack(h, intraday=True) if h is not None and not h.empty else None}
            (OUT / fname(sym)).write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
            c = [x for x in rec["daily"]["c"] if x is not None]
            index.append({"symbol": sym, "file": fname(sym), "last": c[-1] if c else None,
                          "prev": c[-2] if len(c) > 1 else None, "date": rec["daily"]["t"][-1]})
    meta = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "quotes": index, "failed": failed}
    (OUT / "index.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("完成", len(index), "檔；失敗：", failed or "無")


if __name__ == "__main__":
    main()
