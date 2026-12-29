# Stock-viewer 看盤

簡易看盤網站：台股、美股的日／週／月與 60 分 K 線，均線（MA5／10／20／60／240）、成交量、KD／RSI／MACD 副圖、合理區間線、清單訊號、水平線。台股紅漲綠跌，美股綠漲紅跌；鍵盤 ↑↓ 切換股票。

- 網頁：`site/index.html`（圖表用 TradingView 開源的 Lightweight Charts）
- 合理區間：`scripts/fair.py` 自動算（近四季 EPS × 24 個月本益比）；`fair_overrides.json` 裡的代號改用手動的下修情境區間
- 清單訊號：`scripts/fetch.py` 的 `signals()`（季線上下、近 3 日 MACD 交叉、KD > 80 過熱、連續 3 天以上 > 80 高檔鈍化／< 20 低檔）
- 自選清單：`watchlist.json`（改完存檔，幾分鐘後網站就會更新）
  - 也可以在網站左上搜尋框打代號或名稱 →「＋ 加入」→ 在 GitHub 按 Create，約 3 分鐘後出現（只接受 repo 擁有者開的 Issue）
  - 台股上市：`2330.TW`；上櫃：`3491.TWO`；美股：`NVDA`；指數：`^TWII`、`^GSPC`
  - 產業別會自動抓（台股用證交所／櫃買中心資料，美股用 Yahoo）；要自訂就在名稱後面多加一欄，例如 `["2330.TW", "台積電", "晶圓代工"]`
- 資料：GitHub Actions 盤中每 30 分鐘用 yfinance 抓 Yahoo Finance，部署到 GitHub Pages

資料僅供個人參考。
- 主力項目：`business.json`（代號 → 中文說明，可自己改）；沒有寫的股票會用 Yahoo 公司簡介的第一句（英文）
