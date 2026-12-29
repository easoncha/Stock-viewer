"""由 GitHub Issue 標題把股票加進 watchlist.json。
標題格式：加入自選：2317.TW 鴻海 | 觀察中   （名稱、分類可省略）"""
import json
import re
import sys
from pathlib import Path

WL = Path(__file__).resolve().parent.parent / "watchlist.json"


def main(title):
    m = re.match(r"\s*加入自選[:：]\s*([\^A-Za-z0-9.=\-]+)\s*([^|]*?)\s*(?:\|\s*(.+?))?\s*$", title)
    if not m:
        sys.exit(f"標題格式不對：{title}")
    sym, name, group = m.group(1).upper(), m.group(2).strip(), (m.group(3) or "").strip()
    if re.fullmatch(r"\d{4,6}[A-Z]?", sym):
        sym += ".TW"
    wl = json.loads(WL.read_text(encoding="utf-8"))
    if any(it[0] == sym for g in wl["groups"] for it in g["items"]):
        print(f"{sym} 已在清單裡")
        return
    if not group:
        group = "觀察中" if sym.endswith((".TW", ".TWO")) else "美股"
    g = next((g for g in wl["groups"] if g["name"] == group), None)
    if g is None:
        g = {"name": group, "items": []}
        wl["groups"].insert(-1 if wl["groups"] and wl["groups"][-1]["name"] == "指數" else len(wl["groups"]), g)
    g["items"].append([sym, name])
    WL.write_text(json.dumps(wl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已加入 {sym} {name} → {group}")


if __name__ == "__main__":
    main(sys.argv[1])
