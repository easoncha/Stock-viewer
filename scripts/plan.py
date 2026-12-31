"""依「加減碼規劃流程」的風險門檻，替每檔股票整理基本面資料，輸出 site/data/plan.json。
價格類的項目（近一個月漲幅、均量、均線、52 週高低、支撐壓力）由網頁直接用 K 線算。
抓不到的項目一律留空（網頁顯示「缺資料」，不視為通過）。
基本面一天只重算一次：先讀網站上前一次的 plan.json，太舊（超過 18 小時）或缺的代號才重抓。"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import yfinance as yf

FIN_INDUSTRIES = ("金融保險",)


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def finmind(dataset, code, start):
    q = urllib.parse.urlencode({"dataset": dataset, "data_id": code, "start_date": start})
    return pd.DataFrame(_get("https://api.finmindtrade.com/api/v4/data?" + q).get("data", []))


def _num(v):
    try:
        f = float(v)
        return None if pd.isna(f) else f
    except (TypeError, ValueError):
        return None


# ---------- 處置、注意、全額交割（台股） ----------
ALERT_SOURCES = {   # 類別: {市場: [來源（依序試，第一個成功的就用）]}
    "處置股": {"TW": ["https://openapi.twse.com.tw/v1/announcement/punish",
                      "https://www.twse.com.tw/rwd/zh/announcement/punish?response=json", "swag:TW:處置"],
              "TWO": ["https://www.tpex.org.tw/openapi/v1/tpex_disposal_information", "swag:TWO:處置"]},
    "注意股": {"TW": ["https://openapi.twse.com.tw/v1/announcement/notice",
                      "https://www.twse.com.tw/rwd/zh/announcement/notice?response=json", "swag:TW:注意"],
              "TWO": ["https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information", "swag:TWO:注意"]},
    "全額交割股": {"TW": ["https://openapi.twse.com.tw/v1/exchangeReport/TWT85U", "swag:TW:全額交割"],
                  "TWO": ["swag:TWO:全額交割", "swag:TWO:變更交易"]},
}
SWAGGER = {"TW": ("https://openapi.twse.com.tw/v1/swagger.json", "https://openapi.twse.com.tw/v1"),
           "TWO": ("https://www.tpex.org.tw/openapi/swagger.json", "https://www.tpex.org.tw/openapi/v1")}
CODE_KEYS = ("Code", "SecuritiesCompanyCode", "證券代號", "股票代號", "代號", "CompanyCode")
_swag = {}


def _swagger_url(mkt, word):
    """在交易所 OpenAPI 說明檔裡找摘要含關鍵字的路徑。"""
    if mkt not in _swag:
        try:
            spec, base = SWAGGER[mkt]
            paths = _get(spec).get("paths", {})
            _swag[mkt] = [(base + pth, " ".join(str(op.get("summary", "")) + str(op.get("description", ""))
                                               for op in v.values() if isinstance(op, dict)))
                          for pth, v in paths.items()]
        except Exception as e:
            print(f"  警示清單 {mkt} 說明檔抓取失敗：{e}", file=sys.stderr)
            _swag[mkt] = []
    hits = [u for u, txt in _swag[mkt] if word in txt]
    if hits:
        print(f"  警示清單 {mkt} 說明檔找到「{word}」：{hits[:3]}")
    return hits[0] if hits else None


def _codes(rows):
    codes = set()
    if isinstance(rows, dict) and "data" in rows:   # www.twse.com.tw 的 fields/data 格式
        f = rows.get("fields") or []
        i = next((j for j, k in enumerate(f) if "代號" in str(k)), None)
        if i is None:
            raise ValueError(f"找不到代號欄 {f}")
        return {str(r[i]).strip() for r in rows["data"] if len(r) > i}, len(rows["data"]), f[:6]
    if not isinstance(rows, list):
        raise ValueError("格式不是清單")
    for r in rows:
        for k in CODE_KEYS:
            if r.get(k):
                codes.add(str(r[k]).strip())
                break
    return codes, len(rows), list(rows[0].keys())[:6] if rows else []


PLAN_V = 2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def apply_fwd_overrides(items):
    """fwd_overrides.json：手動指定下一年度預估 EPS（取代 Yahoo 共識）。
    成長率：有給 growth 就用；沒給就用 Yahoo 共識隱含的今年 EPS 換算。"""
    try:
        ov = json.load(open(os.path.join(ROOT, "fwd_overrides.json"), encoding="utf-8"))
    except FileNotFoundError:
        return
    for sym, o in ov.items():
        if sym.startswith("_") or sym not in items:
            continue
        rec = items[sym]
        y = rec.get("fwd_yahoo") or rec.get("fwd") or {}
        if y.get("src", "").startswith("Yahoo"):
            rec["fwd_yahoo"] = y
        g = o.get("growth")
        if g is None and y.get("eps") and y.get("growth") is not None:
            base = y["eps"] / (1 + y["growth"] / 100)
            g = round((o["eps"] / base - 1) * 100, 1)
        rec["fwd"] = {"eps": o["eps"], "growth": g, "src": o.get("src", "手動"), "date": o.get("date"),
                      "analysts": None}
        print(f"  規劃 {sym} 預估 EPS 手動指定 {o['eps']}（成長 {g}%，Yahoo 共識 {y.get('eps')}）")


def tw_alerts():
    """{類別: {市場: set(代號) 或 None（抓不到）}}"""
    out = {}
    for kind, mk in ALERT_SOURCES.items():
        out[kind] = {}
        for mkt, urls in mk.items():
            got = None
            for u in urls:
                if u.startswith("swag:"):
                    _, m, w = u.split(":")
                    u = _swagger_url(m, w)
                    if not u:
                        continue
                try:
                    got, n, cols = _codes(_get(u))
                    print(f"  警示清單 {kind} {mkt} {u.split('/')[-1]}：{n} 筆（欄位 {cols}）")
                    break
                except Exception as e:
                    print(f"  警示清單 {kind} {mkt} {u} 抓取失敗：{e}", file=sys.stderr)
            out[kind][mkt] = got
    return out


# ---------- 台股 ----------
def tw_revenue(code):
    df = finmind("TaiwanStockMonthRevenue", code, (date.today() - timedelta(days=500)).isoformat())
    if df.empty:
        return None
    df["k"] = df["revenue_year"].astype(int) * 100 + df["revenue_month"].astype(int)
    m = dict(zip(df["k"], pd.to_numeric(df["revenue"], errors="coerce")))
    last = sorted(m)[-3:]
    prev = [k - 100 for k in last]
    if len(last) < 3 or any(k not in m for k in prev):
        return None
    cur, old = sum(m[k] for k in last), sum(m[k] for k in prev)
    return {"yoy3m": round((cur / old - 1) * 100, 1) if old else None,
            "period": f"{last[0] // 100}/{last[0] % 100:02d}–{last[-1] // 100}/{last[-1] % 100:02d}",
            "latest_yoy": round((m[last[-1]] / m[prev[-1]] - 1) * 100, 1) if m[prev[-1]] else None}


def tw_debt(code):
    df = finmind("TaiwanStockBalanceSheet", code, (date.today() - timedelta(days=400)).isoformat())
    if df.empty:
        return None
    d = df[df["date"] == df["date"].max()]
    def pick(names):
        for n in names:
            v = d[d["type"] == n]["value"]
            if len(v):
                return _num(v.iloc[0])
        return None
    liab = pick(["Liabilities", "TotalLiabilities"])
    assets = pick(["TotalAssets", "Assets"])
    if not liab or not assets:
        return None
    return {"ratio": round(liab / assets * 100, 1), "period": str(d["date"].iloc[0])}


def tw_flows(code):
    start = (date.today() - timedelta(days=14)).isoformat()
    out = {}
    try:
        df = finmind("TaiwanStockInstitutionalInvestorsBuySell", code, start)
        if not df.empty:
            days = sorted(df["date"].unique())[-5:]
            df = df[df["date"].isin(days)]
            df["net"] = pd.to_numeric(df["buy"], errors="coerce") - pd.to_numeric(df["sell"], errors="coerce")
            g = df.groupby("name")["net"].sum()
            pick = lambda *ns: round(sum(g.get(n, 0) for n in ns) / 1000)
            out["inst5"] = {"外資": pick("Foreign_Investor", "Foreign_Dealer_Self"), "投信": pick("Investment_Trust"),
                            "自營商": pick("Dealer_self", "Dealer_Hedging"), "days": len(days)}
    except Exception as e:
        print(f"  {code} 法人資料失敗：{e}", file=sys.stderr)
    try:
        df = finmind("TaiwanStockMarginPurchaseShortSale", code, start)
        if not df.empty:
            df = df.sort_values("date").tail(6)
            b = pd.to_numeric(df["MarginPurchaseTodayBalance"], errors="coerce").tolist()
            out["margin5"] = {"change": int(b[-1] - b[0]), "balance": int(b[-1])}
    except Exception as e:
        print(f"  {code} 融資資料失敗：{e}", file=sys.stderr)
    return out


def tw_next_report():
    """台股財報申報期限（推估）：年報 3/31、Q1 5/15、Q2 8/14、Q3 11/14"""
    t = date.today()
    ds = [date(y, m, d) for y in (t.year, t.year + 1) for m, d in ((3, 31), (5, 15), (8, 14), (11, 14))]
    n = min(x for x in ds if x >= t)
    return {"date": n.isoformat(), "days": (n - t).days, "kind": "財報申報期限（推估）"}


# ---------- 共用（Yahoo） ----------
def yahoo_part(sym):
    tk = yf.Ticker(sym)
    out = {}
    try:
        info = tk.info or {}
    except Exception:
        info = {}
    out["sector"] = info.get("sector")
    if info.get("trailingEps") is not None:
        out["eps_ttm"] = _num(info.get("trailingEps"))
    try:
        ee = tk.earnings_estimate
        if ee is not None and not ee.empty and "+1y" in ee.index:
            nxt, cur = ee.loc["+1y"], ee.loc["0y"] if "0y" in ee.index else None
            eps = _num(nxt.get("avg"))
            g = _num(nxt.get("growth"))
            if g is None and cur is not None and _num(cur.get("avg")):
                g = eps / _num(cur.get("avg")) - 1 if eps else None
            out["fwd"] = {"eps": eps, "growth": round(g * 100, 1) if g is not None else None,
                          "analysts": _num(nxt.get("numberOfAnalysts")), "src": "Yahoo Finance 分析師共識（下一會計年度）",
                          "date": date.today().isoformat()}
    except Exception as e:
        print(f"  {sym} 預估 EPS 失敗：{e}", file=sys.stderr)
    return out, tk


def us_part(sym, tk):
    out = {}
    try:
        q = tk.quarterly_income_stmt
        if q is not None and not q.empty and "Total Revenue" in q.index:
            r = q.loc["Total Revenue"].dropna()
            if len(r) >= 5:
                out["rev"] = {"yoy3m": round((r.iloc[0] / r.iloc[4] - 1) * 100, 1),
                              "period": f"{r.index[0]:%Y-%m}（最近一季）"}
    except Exception as e:
        print(f"  {sym} 營收失敗：{e}", file=sys.stderr)
    try:
        b = tk.quarterly_balance_sheet
        if b is not None and not b.empty:
            liab = next((b.loc[k].dropna() for k in ("Total Liabilities Net Minority Interest", "Total Liab") if k in b.index), None)
            assets = b.loc["Total Assets"].dropna() if "Total Assets" in b.index else None
            if liab is not None and assets is not None and len(liab) and len(assets):
                out["debt"] = {"ratio": round(liab.iloc[0] / assets.iloc[0] * 100, 1), "period": f"{assets.index[0]:%Y-%m}"}
    except Exception as e:
        print(f"  {sym} 負債比失敗：{e}", file=sys.stderr)
    try:
        cal = tk.calendar or {}
        ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if ed:
            d0 = min(pd.Timestamp(x).date() for x in ed)
            out["event"] = {"date": d0.isoformat(), "days": (d0 - date.today()).days, "kind": "財報"}
    except Exception as e:
        print(f"  {sym} 財報日失敗：{e}", file=sys.stderr)
    return out


def build(symbols, industries, prev):
    """symbols: [(代號, 最新收盤)]；prev：前一次的 plan.json（可用就沿用）"""
    now = datetime.now(timezone.utc)
    items = {}
    fresh = prev and prev.get("v") == PLAN_V and prev.get("updated") and \
        now - datetime.fromisoformat(prev["updated"]) < timedelta(hours=18)
    # 警示名單每次都重抓（每天會變、只要幾個請求）
    alerts = tw_alerts() if any(s.endswith((".TW", ".TWO")) for s, _ in symbols) else None
    def mark(sym, rec):
        if alerts is not None and sym.endswith((".TW", ".TWO")):
            code, mkt = sym.split(".")[0], ("TWO" if sym.endswith(".TWO") else "TW")
            rec["alerts"] = {k: (None if v.get(mkt) is None else code in v[mkt]) for k, v in alerts.items()}
    for sym, last in symbols:
        if fresh and sym in prev.get("items", {}):
            items[sym] = prev["items"][sym]
            mark(sym, items[sym])
            continue
        rec = {"fin": industries.get(sym) in FIN_INDUSTRIES}
        try:
            y, tk = yahoo_part(sym)
            rec.update({k: v for k, v in y.items() if k != "sector"})
            if y.get("sector") == "Financial Services":
                rec["fin"] = True
            if sym.endswith((".TW", ".TWO")):
                code = sym.split(".")[0]
                for key, fn in (("rev", tw_revenue), ("debt", tw_debt)):
                    try:
                        v = fn(code)
                        if v:
                            rec[key] = v
                    except Exception as e:
                        print(f"  {sym} {key} 失敗：{e}", file=sys.stderr)
                rec.update(tw_flows(code))
                rec["event"] = tw_next_report()
                mark(sym, rec)
            else:
                rec.update(us_part(sym, tk))
        except Exception as e:
            print(f"  {sym} 規劃資料失敗：{e}", file=sys.stderr)
        old = (prev or {}).get("items", {}).get(sym) or {}
        for k in ("fwd", "rev", "debt", "eps_ttm", "inst5", "margin5", "event"):
            if rec.get(k) is None and old.get(k) is not None:   # 這次抓不到就沿用上一次
                rec[k] = old[k]
        items[sym] = rec
        f = rec.get("fwd") or {}
        print(f"  規劃 {sym:<10} 預估EPS {f.get('eps')} 成長 {f.get('growth')}%  營收 {rec.get('rev', {}).get('yoy3m')}%"
              f"  負債比 {rec.get('debt', {}).get('ratio')}%  事件 {rec.get('event', {}).get('date')}  警示 {rec.get('alerts')}")
    apply_fwd_overrides(items)
    return {"v": PLAN_V, "updated": now.isoformat(timespec="seconds") if not fresh else prev["updated"],
            "alerts_checked": now.isoformat(timespec="seconds"), "items": items}


def load_prev():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" not in repo:
        return None
    owner, name = repo.split("/")
    try:
        return _get(f"https://{owner}.github.io/{name}/data/plan.json?x={datetime.now().timestamp():.0f}")
    except Exception:
        return None
