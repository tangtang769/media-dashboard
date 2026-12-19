#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成静态看板：抓取各媒体最新稿件 → 生成自包含的 index.html（数据内嵌）
用于部署到云端静态托管，得到固定的公网网址。

用法：python build_static.py
输出：web/index.html
"""

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import monitor as M  # noqa: E402

CFG = M.load_config()
OUT_DIR = os.path.join(HERE, "docs")   # GitHub Pages 要求根目录或 /docs


def clean_items(src, raw):
    import re
    flt = CFG.get("filter", {})
    min_len = flt.get("min_title_len", 9)
    max_len = flt.get("max_title_len", 80)
    excludes = flt.get("exclude_words", [])
    ex_rx = re.compile(flt.get("exclude_regex", r"^\s*$"))
    seen, out = set(), []
    for title, link in raw:
        if not (min_len <= len(title) <= max_len):
            continue
        if any(w and w in title for w in excludes):
            continue
        if ex_rx.search(title):
            continue
        key = M.normalize_url(link)
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": title, "url": link})
        if len(out) >= src.get("limit", 15):
            break
    return out


def fetch_one(src):
    name = src["name"]
    try:
        html_text = M.fetch(src["url"], CFG.get("request_timeout", 20))
        raw = M.parse_links(html_text, src["url"], src["link_regex"], src.get("prefix", ""))
        items = clean_items(src, raw)
        return name, {"name": name, "error": None, "items": items, "count": len(items)}
    except Exception as e:
        return name, {"name": name, "error": f"{type(e).__name__}", "items": [], "count": 0}


def collect():
    t0 = time.time()
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        for f in as_completed([ex.submit(fetch_one, s) for s in CFG["sources"]]):
            name, data = f.result()
            got[name] = data
    ordered = [got.get(s["name"], {"name": s["name"], "error": "未返回", "items": [], "count": 0})
               for s in CFG["sources"]]
    ok = [s for s in ordered if not s["error"]]
    return {
        "updated_at": time.strftime("%Y-%m-%d %H:%M"),
        "elapsed": round(time.time() - t0, 1),
        "source_total": len(ordered),
        "source_ok": len(ok),
        "article_total": sum(s["count"] for s in ordered),
        "sources": ordered,
    }


def main():
    data = collect()
    os.makedirs(OUT_DIR, exist_ok=True)


    with open(os.path.join(OUT_DIR, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    tpl_path = os.path.join(HERE, "static_template.html")
    with open(tpl_path, "r", encoding="utf-8") as f:
        tpl = f.read()

    embedded = json.dumps(data, ensure_ascii=False)
    html = tpl.replace("/*__DATA__*/null", embedded)

    out = os.path.join(OUT_DIR, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"已生成 {out}")
    print(f"  {data['source_ok']}/{data['source_total']} 源在线，{data['article_total']} 条稿件，耗时 {data['elapsed']}s")


if __name__ == "__main__":
    main()
