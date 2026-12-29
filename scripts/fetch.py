"""抓 watchlist.json 裡每一檔的日 K（上市至今）與 60 分 K（近 60 天），存成 site/data/*.json。
由 GitHub Actions 定時執行；本機也可以跑：python scripts/fetch.py"""
import json
import math
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import urllib.request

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


# ---------- 產業別 ----------
TW_IND = {"01": "水泥工業", "02": "食品工業", "03": "塑膠工業", "04": "紡織纖維", "05": "電機機械",
          "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙工業", "10": "鋼鐵工業", "11": "橡膠工業",
          "12": "汽車工業", "14": "建材營造", "15": "航運業", "16": "觀光餐旅", "17": "金融保險",
          "18": "貿易百貨", "20": "其他", "21": "化學工業", "22": "生技醫療", "23": "油電燃氣",
          "24": "半導體業", "25": "電腦及週邊設備業", "26": "光電業", "27": "通信網路業",
          "28": "電子零組件業", "29": "電子通路業", "30": "資訊服務業", "31": "其他電子業",
          "32": "文化創意業", "33": "農業科技業", "34": "電子商務", "35": "綠能環保", "36": "數位雲端",
          "37": "運動休閒", "38": "居家生活"}
US_IND = {"Semiconductors": "半導體", "Semiconductor Equipment & Materials": "半導體設備與材料",
          "Consumer Electronics": "消費電子", "Internet Retail": "網路零售",
          "Internet Content & Information": "網路內容與資訊", "Auto Manufacturers": "汽車製造",
          "Software - Infrastructure": "基礎架構軟體", "Software - Application": "應用軟體",
          "Communication Equipment": "通訊設備", "Computer Hardware": "電腦硬體",
          "Electronic Components": "電子零組件", "Information Technology Services": "資訊服務",
          "Banks - Diversified": "綜合銀行", "Credit Services": "信用服務", "Insurance - Diversified": "綜合保險",
          "Drug Manufacturers - General": "製藥", "Biotechnology": "生物科技", "Medical Devices": "醫療器材",
          "Oil & Gas Integrated": "綜合油氣", "Aerospace & Defense": "航太與國防", "Discount Stores": "量販零售",
          "Entertainment": "娛樂", "Telecom Services": "電信服務", "Restaurants": "餐飲",
          "Specialty Retail": "專門零售", "Beverages - Non-Alcoholic": "非酒精飲料",
          "Household & Personal Products": "家用與個人用品", "Utilities - Regulated Electric": "電力公用事業"}


def _get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def tw_industries():
    """證交所、櫃買中心公開資料：公司代號 → 產業別（抓不到就回傳空的）"""
    out = {}
    for url, kc, ki in [("https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "公司代號", "產業別"),
                        ("https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O",
                         "SecuritiesCompanyCode", "SecuritiesIndustryCode")]:
        try:
            for r in _get_json(url):
                c, i = str(r.get(kc, "")).strip(), str(r.get(ki, "")).strip()
                if c and i:
                    out[c] = TW_IND.get(i.zfill(2), i)
        except Exception as e:
            print(f"  產業別資料抓取失敗 {url}：{e}", file=sys.stderr)
    return out


def industry(sym, tw_map, manual=None):
    if manual:
        return manual
    if sym.startswith("^"):
        return "指數"
    if sym.endswith((".TW", ".TWO")):
        code = sym.split(".")[0]
        if code in tw_map:
            return tw_map[code]
        if code.startswith("00"):
            return "ETF"
    try:
        info = yf.Ticker(sym).info or {}
        if info.get("quoteType") == "ETF":
            return "ETF"
        ind = info.get("industry") or info.get("sector") or ""
        return US_IND.get(ind.replace("—", " - "), ind)
    except Exception:
        return ""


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
    tw_map = tw_industries()
    for g in wl["groups"]:
        for it in g["items"]:
            sym, name = it[0], it[1]
            manual = it[2] if len(it) > 2 else None
            print(sym, name)
            d, h = fetch(sym)
            if d is None:
                failed.append(sym)
                continue
            ind = industry(sym, tw_map, manual)
            rec = {"symbol": sym, "name": name, "industry": ind, "daily": pack(d),
                   "hourly": pack(h, intraday=True) if h is not None and not h.empty else None}
            (OUT / fname(sym)).write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
            c = [x for x in rec["daily"]["c"] if x is not None]
            index.append({"symbol": sym, "file": fname(sym), "industry": ind, "last": c[-1] if c else None,
                          "prev": c[-2] if len(c) > 1 else None, "date": rec["daily"]["t"][-1]})
    meta = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "quotes": index, "failed": failed}
    (OUT / "index.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("完成", len(index), "檔；失敗：", failed or "無")


if __name__ == "__main__":
    main()
