"""由 GitHub Issue 標題把股票加進 watchlist.json。
標題格式：加入自選：2317.TW 鴻海 | 觀察中   （名稱、分類可省略）"""
import json
import re
import sys
from pathlib import Path

WL = Path(__file__).resolve().parent.parent / "watchlist.json"


def new_group(name):
    wl = json.loads(WL.read_text(encoding="utf-8"))
    if any(g["name"] == name for g in wl["groups"]):
        print(f"分類「{name}」已存在")
        return
    i = next((i for i, g in enumerate(wl["groups"]) if g["name"] == "指數"), len(wl["groups"]))
    wl["groups"].insert(i, {"name": name, "items": []})
    WL.write_text(json.dumps(wl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已新增分類「{name}」")


def star(sym, on):
    wl = json.loads(WL.read_text(encoding="utf-8"))
    s = set(wl.get("stars", []))
    s.add(sym) if on else s.discard(sym)
    wl["stars"] = sorted(s)
    WL.write_text(json.dumps(wl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(title):
    s = re.match(r"\s*(加星號|取消星號)[:：]\s*([A-Za-z0-9.\-]+)\s*$", title)
    if s:
        star(s.group(2).upper(), s.group(1) == "加星號")
        return
    g = re.match(r"\s*新增分類[:：]\s*(.{1,20}?)\s*$", title)
    if g:
        new_group(g.group(1))
        return
    m = re.match(r"\s*加入自選[:：]\s*([\^A-Za-z0-9.=\-]+)\s*([^|]*?)\s*(?:\|\s*(.+?))?\s*$", title)
    if not m:
        sys.exit(f"標題格式不對：{title}")
    sym, name, group = m.group(1).upper(), m.group(2).strip(), (m.group(3) or "").strip()
    if re.fullmatch(r"\d{4,6}[A-Z]?", sym):
        sym += ".TW"
    wl = json.loads(WL.read_text(encoding="utf-8"))
    if not group:
        group = "指數" if sym.startswith("^") else "觀察中" if sym.endswith((".TW", ".TWO")) else "日股" if sym.endswith(".T") else "美股"
    g = next((g for g in wl["groups"] if g["name"] == group), None)
    if g is not None and any(it[0] == sym for it in g["items"]):  # 各分類分開，只檢查同一分類
        print(f"{sym} 已在「{group}」裡")
        return
    if g is None:
        g = {"name": group, "items": []}
        wl["groups"].insert(-1 if wl["groups"] and wl["groups"][-1]["name"] == "指數" else len(wl["groups"]), g)
    g["items"].append([sym, name])
    WL.write_text(json.dumps(wl, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已加入 {sym} {name} → {group}")


if __name__ == "__main__":
    main(sys.argv[1])
