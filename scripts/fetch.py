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

import pandas as pd
import yfinance as yf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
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


def _roc(d):
    """民國日期 1151229 或 115/12/29 → 2026-12-29"""
    d = re.sub(r"\D", "", str(d or ""))
    if len(d) == 7:
        return f"{int(d[:3]) + 1911}-{d[3:5]}-{d[5:]}"
    if len(d) == 8:
        return f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return None


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


TW_LATEST = {}  # Yahoo 代號 → (日期, 開, 高, 低, 收, 量)，證交所／櫃買中心的最新一天


def twii_latest():
    try:
        rows = _get_json("https://openapi.twse.com.tw/v1/indicesReport/MI_5MINS_HIST")
        r = rows[-1]
        day = _roc(r.get("Date"))
        o, h, l, c = (_f(r.get(k)) for k in ("OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex"))
        if day and c:
            TW_LATEST["^TWII"] = (day, o or c, h or c, l or c, c, 0)
        return day
    except Exception as e:
        print(f"  加權指數最新資料抓取失敗：{e}", file=sys.stderr)
        return None


def tw_directory():
    """全部上市、上櫃股票與 ETF 的代號和名稱，給網頁搜尋用；順便記下最新一天的開高低收"""
    out = []
    twse_day = twii_latest()
    for url, kc, kn, suf in [
        ("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", "Code", "Name", ".TW"),
        ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes",
         "SecuritiesCompanyCode", "CompanyName", ".TWO")]:
        try:
            for r in _get_json(url):
                c, n = str(r.get(kc, "")).strip(), str(r.get(kn, "")).strip()
                if c and n and re.fullmatch(r"[0-9A-Z]{4,6}", c):
                    out.append([c + suf, n])
                    if suf == ".TW":
                        day = _roc(r.get("Date")) or twse_day
                        ohlcv = [_f(r.get(k)) for k in ("OpeningPrice", "HighestPrice", "LowestPrice",
                                                        "ClosingPrice", "TradeVolume")]
                    else:
                        day = _roc(r.get("Date"))
                        ohlcv = [_f(r.get(k)) for k in ("Open", "High", "Low", "Close", "TradingShares")]
                    if day and all(x is not None for x in ohlcv[:4]) and ohlcv[3] > 0:
                        TW_LATEST[c + suf] = (day, *ohlcv[:4], ohlcv[4] or 0)
        except Exception as e:
            print(f"  股票清單抓取失敗 {url}：{e}", file=sys.stderr)
    return out


JP_IND = {}   # 東證代號 → 33 業種（日文）


def jp_directory():
    """東證上市銘柄一覽（JPX 每月更新的 Excel）：給日文畫面搜尋日股用"""
    import io
    import pandas as pd
    try:
        page = urllib.request.urlopen(urllib.request.Request(
            "https://www.jpx.co.jp/markets/statistics-equities/misc/01.html", headers={"User-Agent": "Mozilla/5.0"}),
            timeout=30).read().decode("utf-8", "ignore")
        from urllib.parse import urljoin
        base = "https://www.jpx.co.jp/markets/statistics-equities/misc/01.html"
        m = re.search(r'href="([^"]+data_j\.xlsx?)"', page)   # 2026 年底起是 .xlsx
        url = urljoin(base, m.group(1)) if m else urljoin(base, "tvdivq0000001vg2-att/data_j.xlsx")
        print(f"  東證銘柄一覽：{url}")
        raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()
        df = pd.read_excel(io.BytesIO(raw), dtype=str)
        out = []
        for _, r in df.iterrows():
            c, n = str(r.get("コード", "")).strip(), str(r.get("銘柄名", "")).strip()
            if not re.fullmatch(r"[0-9][0-9A-Z]{3}", c) or not n:
                continue
            out.append([c + ".T", n])
            mk, ind = str(r.get("市場・商品区分", "")), str(r.get("33業種区分", "")).strip()
            JP_IND[c] = "ETF" if "ETF" in mk or "ETN" in mk else "REIT" if "REIT" in mk else \
                (ind if ind and ind not in ("-", "nan") else "")
        print(f"  東證銘柄一覽：{len(out)} 檔")
        return out
    except Exception as e:
        print(f"  東證銘柄一覽抓取失敗：{e}", file=sys.stderr)
        return []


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
    if sym.endswith(".T") and JP_IND.get(sym[:-2]):
        return JP_IND[sym[:-2]]
    info = _info(sym)
    if info.get("quoteType") == "ETF":
        return "ETF"
    ind = info.get("industry") or info.get("sector") or ""
    return US_IND.get(ind.replace("—", " - "), ind)


_INFO = {}


def _info(sym):
    if sym not in _INFO:
        try:
            _INFO[sym] = yf.Ticker(sym).info or {}
        except Exception:
            _INFO[sym] = {}
    return _INFO[sym]


def fetch(sym, tries=3):
    for i in range(tries):
        try:
            tk = yf.Ticker(sym)
            d = tk.history(period="max", interval="1d", auto_adjust=False)
            if d.empty:
                raise RuntimeError("no daily data")
            # 上市至今的資料有時少了最近一兩天，用近一個月的日 K 補上（同一天以近期資料為準）
            try:
                r = tk.history(period="1mo", interval="1d", auto_adjust=False)
                if not r.empty:
                    recent = {x.strftime("%Y-%m-%d") for x in r.index}
                    keep = [x.strftime("%Y-%m-%d") not in recent for x in d.index]
                    d = pd.concat([d[keep], r]).sort_index()
            except Exception as e:
                print(f"  {sym} 近期日K補抓失敗：{e}", file=sys.stderr)
            h = tk.history(period="60d", interval="60m", auto_adjust=False)
            d = d.dropna(subset=["Open", "High", "Low", "Close"])  # Yahoo 常給當天一筆空值
            # Yahoo 日 K 還沒出最新一天時（ETF、指數常晚一點），用證交所／櫃買中心當天的開高低收補上
            if sym in TW_LATEST:
                day, o, hi, lo, c, v = TW_LATEST[sym]
                if day > d.index[-1].strftime("%Y-%m-%d"):
                    d = pd.concat([d[["Open", "High", "Low", "Close", "Volume"]],
                                   pd.DataFrame({"Open": [o], "High": [hi], "Low": [lo], "Close": [c],
                                                 "Volume": [v]}, index=[pd.Timestamp(day, tz=d.index.tz)])])
            # 還是沒有的話，用 60 分 K 合成那一天
            try:
                if h is not None and not h.empty:
                    last = d.index[-1].strftime("%Y-%m-%d")
                    hd = h.dropna(subset=["Open", "Close"])
                    days = sorted({x.strftime("%Y-%m-%d") for x in hd.index if x.strftime("%Y-%m-%d") > last})
                    rows = []
                    for day in days:
                        g = hd[[x.strftime("%Y-%m-%d") == day for x in hd.index]]
                        rows.append(pd.DataFrame({"Open": [g["Open"].iloc[0]], "High": [g["High"].max()],
                                                  "Low": [g["Low"].min()], "Close": [g["Close"].iloc[-1]],
                                                  "Volume": [g["Volume"].sum()]},
                                                 index=[g.index[0].normalize()]))
                    if rows:
                        d = pd.concat([d[["Open", "High", "Low", "Close", "Volume"]]] + rows)
            except Exception as e:
                print(f"  {sym} 用 60 分 K 補日 K 失敗：{e}", file=sys.stderr)
            return d, h
        except Exception as e:  # 網路不穩就重試
            print(f"  {sym} 第 {i + 1} 次失敗：{e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None, None


def signals(daily):
    """清單上的訊號（用日 K）：季線上下、近 3 日 MACD 交叉或趨勢轉變、KD 過熱／高檔鈍化／低檔"""
    rows = [(h, l, c) for h, l, c in zip(daily["h"], daily["l"], daily["c"]) if c is not None]
    if len(rows) < 60:
        return []
    close = [r[2] for r in rows]
    out = ["季線上" if close[-1] > sum(close[-60:]) / 60 else "季線下"]
    e12 = e26 = close[0]
    sig, hist = 0.0, []
    for c in close:
        e12 += (c - e12) * 2 / 13
        e26 += (c - e26) * 2 / 27
        sig += (e12 - e26 - sig) * 0.2
        hist.append(e12 - e26 - sig)
    crossed = False
    for i in (-1, -2, -3):  # 取最近一次交叉
        if (hist[i] > 0) != (hist[i - 1] > 0):
            out.append("MACD金叉" if hist[i] > 0 else "MACD死叉")
            crossed = True
            break
    # MACD 趨勢轉變：柱狀體連續 3 天以上往同一方向走之後，近 3 日內轉向（已經交叉就不重複標）
    if not crossed:
        diff = [hist[j] - hist[j - 1] for j in range(len(hist) - 12, len(hist))]
        for i in (-1, -2, -3):
            prev = diff[i - 3:i]
            if diff[i] > 0 and all(x < 0 for x in prev):
                out.append("MACD轉強")
                break
            if diff[i] < 0 and all(x > 0 for x in prev):
                out.append("MACD轉弱")
                break
    k, hot = 50.0, 0  # hot：K 連續大於 80 的天數
    for i in range(8, len(rows)):
        w = rows[i - 8:i + 1]
        hi, lo = max(r[0] for r in w), min(r[1] for r in w)
        k = k * 2 / 3 + ((rows[i][2] - lo) / (hi - lo) * 100 if hi > lo else 50) / 3
        hot = hot + 1 if k > 80 else 0
    if k > 80:
        out.append("KD過熱")
        if hot >= 3:
            out.append("高檔鈍化")
    elif k < 20:
        out.append("KD低檔")
    return out


def main():
    wl = json.loads((ROOT / "watchlist.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    index, failed, seen = [], [], set()
    tw_map = tw_industries()
    bz_path = ROOT / "business.json"   # 主力項目：手動整理的中文說明，沒有的用 Yahoo 公司簡介第一句
    business = json.loads(bz_path.read_text(encoding="utf-8")) if bz_path.exists() else {}
    directory = tw_directory()
    jp_dir = jp_directory()
    dir_names = dict(directory + jp_dir)
    if directory:
        (OUT / "symbols.json").write_text(json.dumps(directory, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
    if jp_dir:
        (OUT / "symbols_jp.json").write_text(json.dumps(jp_dir, ensure_ascii=False, separators=(",", ":")),
                                             encoding="utf-8")
    for g in wl["groups"]:
        for it in g["items"]:
            sym, name = it[0], (it[1] if len(it) > 1 else "")
            manual = it[2] if len(it) > 2 else None
            if sym in seen:  # 同一檔可能同時在兩個分類，只抓一次
                continue
            seen.add(sym)
            print(sym, name)
            d, h = fetch(sym)
            if d is None:
                failed.append(sym)
                continue
            ind = industry(sym, tw_map, manual)
            if not name:  # 從網頁加入、沒有名稱的股票，用 Yahoo 的簡稱
                name = dir_names.get(sym) or _info(sym).get("shortName") or sym
            rec = {"symbol": sym, "name": name, "industry": ind, "daily": pack(d),
                   "hourly": pack(h, intraday=True) if h is not None and not h.empty else None}
            (OUT / fname(sym)).write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")),
                                          encoding="utf-8")
            c = [x for x in rec["daily"]["c"] if x is not None]
            biz = business.get(sym) or ("" if sym.startswith("^") or ind in ("ETF", "指數") else
                                        re.split(r"(?<=\.)\s", (_info(sym).get("longBusinessSummary") or "").strip())[0][:120])
            index.append({"symbol": sym, "name": name, "file": fname(sym), "industry": ind, "business": biz, "last": c[-1] if c else None,
                          "prev": c[-2] if len(c) > 1 else None, "date": rec["daily"]["t"][-1], "signals": signals(rec["daily"])})
    # 合理區間（股票才算；指數、ETF 不算）
    try:
        import fair
        ov_path = ROOT / "fair_overrides.json"
        overrides = json.loads(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
        recs = [(q["symbol"], json.loads((OUT / q["file"]).read_text(encoding="utf-8"))["daily"]) for q in index
                if not q["symbol"].startswith("^") and q["industry"] not in ("ETF", "指數")]
        (OUT.parent / "fair.json").write_text(json.dumps(fair.compute(recs, overrides), ensure_ascii=False, indent=1),
                                             encoding="utf-8")
    except Exception as e:
        print(f"  合理區間整體失敗：{e}", file=sys.stderr)
    # 依規劃分析用的基本面資料（一天重算一次）
    try:
        import plan
        syms = [(q["symbol"], q["last"]) for q in index if not q["symbol"].startswith("^") and q["industry"] not in ("ETF", "指數")]
        inds = {q["symbol"]: q["industry"] for q in index}
        (OUT / "plan.json").write_text(json.dumps(plan.build(syms, inds, plan.load_prev()), ensure_ascii=False),
                                       encoding="utf-8")
    except Exception as e:
        print(f"  規劃資料整體失敗：{e}", file=sys.stderr)
    # 市場情緒：VIX 與各市場大盤（不在自選清單的才另外抓，只給網頁讀）
    for aux in ["^VIX", "^N225", "^GSPC", "^TWII"]:
        if aux in seen:
            continue
        try:
            d, _ = fetch(aux)
            if d is not None:
                (OUT / fname(aux)).write_text(json.dumps({"symbol": aux, "daily": pack(d)}, separators=(",", ":")),
                                              encoding="utf-8")
        except Exception as e:
            print(f"  {aux} 失敗：{e}", file=sys.stderr)
    meta = {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "quotes": index, "failed": failed}
    (OUT / "index.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    for q in index:
        tw = TW_LATEST.get(q["symbol"])
        print(f"  {q['symbol']:<10} 最後日期 {q['date']}  收 {q['last']}  產業 {q['industry']}"
              + (f"  （證交所／櫃買：{tw[0]} 收 {tw[4]}）" if tw else ""))
    print("證交所／櫃買最新資料筆數：", len(TW_LATEST))
    print("完成", len(index), "檔；失敗：", failed or "無")


if __name__ == "__main__":
    main()
