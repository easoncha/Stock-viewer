# Stock-viewer 看盤

簡易看盤網站：台股、美股的日／週／月與 60 分 K 線，均線（MA5／20／60）、成交量、水平線。

- 網頁：`site/index.html`（圖表用 TradingView 開源的 Lightweight Charts）
- 自選清單：`watchlist.json`（改完存檔，幾分鐘後網站就會更新）
  - 台股上市：`2330.TW`；上櫃：`3491.TWO`；美股：`NVDA`；指數：`^TWII`、`^GSPC`
- 資料：GitHub Actions 盤中每 30 分鐘用 yfinance 抓 Yahoo Finance，部署到 GitHub Pages

資料僅供個人參考。
