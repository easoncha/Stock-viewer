"""收盤後依技術面更新「每週分析結果」清單（fetch.py 之後執行，只用已收盤的日 K）。
移出：收盤在季線下且季線下彎。放入：收盤在月線、季線之上且 MACD 柱為正。其餘維持原狀。
有星號（watchlist.json 的 stars）一律保留在清單。auto.blocked 是風險檢查暫緩／不做，不自動放入。"""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LIST = "每週分析結果"


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def save(p, d):
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def closed_bars(sym, d, now=None):
    """去掉盤中還沒收完的今天那一根"""
    tz, end = ("Asia/Taipei", (13, 40)) if sym.endswith((".TW", ".TWO")) else ("America/New_York", (16, 10))
    now = now or datetime.now(ZoneInfo(tz))
    n = len(d["t"])
    if n and d["t"][-1] == now.strftime("%Y-%m-%d") and (now.hour, now.minute) < end:
        n -= 1
    return {k: v[:n] for k, v in d.items()}


def ema(a, n):
    k, p, out = 2 / (n + 1), a[0], []
    for v in a:
        p = v * k + p * (1 - k)
        out.append(p)
    return out


def indicators(d):
    t, h, l, c = d["t"], d["h"], d["l"], d["c"]
    if len(c) < 70:
        return None

    def ma(n, e=len(c)):
        return sum(c[e - n:e]) / n if e >= n else None
    macd = [a - b for a, b in zip(ema(c, 12), ema(c, 26))]
    hist = [a - b for a, b in zip(macd, ema(macd, 9))]
    k = dd = 50.0
    for i in range(8, len(c)):
        hi, lo = max(h[i - 8:i + 1]), min(l[i - 8:i + 1])
        r = 50 if hi == lo else (c[i] - lo) / (hi - lo) * 100
        k = k * 2 / 3 + r / 3
        dd = dd * 2 / 3 + k / 3
    return {"date": t[-1], "c": c[-1], "m20": ma(20), "m60": ma(60), "m60_prev": ma(60, len(c) - 10),
            "m240": ma(240), "hist": hist[-1], "hist_prev": hist[-2], "k": k, "d": dd}


def down(x):
    return x["c"] < x["m60"] and x["m60"] < x["m60_prev"]


def strong(x):
    return x["c"] > x["m20"] and x["c"] > x["m60"] and x["hist"] > 0


def describe(x, starred):
    state = "下跌趨勢" if down(x) else "技術面好" if strong(x) else "整理中"
    if down(x) and starred:
        state += "（星號保留）"

    def pos(name, v):
        return f"{name} {v:,.1f} {'上' if x['c'] >= v else '下'}"
    mas = [pos("月線", x["m20"]), pos("季線", x["m60"])] + ([pos("年線", x["m240"])] if x["m240"] else [])
    bar = ("紅柱" if x["hist"] > 0 else "綠柱") + ("放大" if abs(x["hist"]) > abs(x["hist_prev"]) else "縮小")
    return (f"{state}；收盤 {x['c']:,.2f}；{'、'.join(mas)}；季線{'下彎' if x['m60'] < x['m60_prev'] else '上彎'}；"
            f"KD {x['k']:.0f}／{x['d']:.0f}；MACD {bar}")


def screen(wl, ana, ind):
    """ind：代號 → indicators()。直接修改 wl 與 ana。"""
    auto, stars = wl.get("auto", {}), set(wl.get("stars", []))
    groups = {g["name"]: g for g in wl["groups"]}
    items = groups[LIST]["items"]
    for sym, name in auto.get("pool", []):
        inside = any(s == sym for s, _ in items)
        x = ind.get(sym)
        if not inside and (sym in stars or (x and strong(x) and sym not in auto.get("blocked", []))):
            items.append([sym, name])
        elif inside and sym not in stars and x and down(x):
            items[:] = [it for it in items if it[0] != sym]
            # 其他分類都沒有的話放回台股／美股，圖表資料才會繼續抓
            if not any(s == sym for g in wl["groups"] for s, _ in g["items"]):
                groups["台股" if sym.endswith((".TW", ".TWO")) else "美股"]["items"].append([sym, name])
        if x:
            a = ana["items"].setdefault(sym, {"verdict": "僅技術面，基本面未分析", "rows": []})
            text = describe(x, sym in stars)
            a["asof"] = f"{x['date']} 收盤（技術面自動更新）"
            row = next((r for r in a["rows"] if r[0] == "技術"), None)
            if row:
                row[1] = text
            else:
                a["rows"].append(["技術", text])


def main():
    wp, ap = ROOT / "watchlist.json", ROOT / "site" / "analysis.json"
    wl, ana = load(wp), load(ap)
    ind = {}
    for sym, _ in wl.get("auto", {}).get("pool", []):
        f = ROOT / "site" / "data" / (re.sub(r"[^A-Za-z0-9._-]", "_", sym) + ".json")
        if f.exists():
            x = indicators(closed_bars(sym, load(f)["daily"]))
            if x:
                ind[sym] = x
    screen(wl, ana, ind)
    save(wp, wl)
    save(ap, ana)


if __name__ == "__main__":
    main()
