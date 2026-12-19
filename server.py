#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
媒体日更看板 · 本地服务
- 提供 /api/news 接口：实时抓取各媒体官网最新稿件
- 提供 / 首页：可视化看板（带刷新按钮）

用法：
  python server.py            # 启动，默认 http://127.0.0.1:8899
  python server.py 9000       # 指定端口

仅依赖标准库 + lxml。抓取逻辑复用同目录 monitor.py。
"""

import json
import os
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import monitor as M  # noqa: E402

CFG = M.load_config()
DASHBOARD = os.path.join(HERE, "dashboard.html")

_cache = {"payload": None, "ts": 0}
_lock = threading.Lock()
CACHE_TTL = 15  # 秒；同一波刷新 15 秒内复用，避免重复打站点


def _clean_items(src, raw):
    flt = CFG.get("filter", {})
    min_len = flt.get("min_title_len", 9)
    max_len = flt.get("max_title_len", 80)
    excludes = flt.get("exclude_words", [])
    import re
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
        items = _clean_items(src, raw)
        return name, {"name": name, "error": None, "items": items, "count": len(items)}
    except Exception as e:
        return name, {"name": name, "error": f"{type(e).__name__}: {e}", "items": [], "count": 0}


def collect_all():
    """并发抓取全部源，按配置顺序返回。"""
    t0 = time.time()
    got = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = [ex.submit(fetch_one, s) for s in CFG["sources"]]
        for f in as_completed(futs):
            name, data = f.result()
            got[name] = data

    ordered = [got.get(s["name"], {"name": s["name"], "error": "未返回", "items": [], "count": 0})
               for s in CFG["sources"]]
    ok = [s for s in ordered if not s["error"]]
    return {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "elapsed": round(time.time() - t0, 1),
        "source_total": len(ordered),
        "source_ok": len(ok),
        "article_total": sum(s["count"] for s in ordered),
        "sources": ordered,
    }


def get_payload(force=False):
    now = time.time()
    with _lock:
        if not force and _cache["payload"] and now - _cache["ts"] < CACHE_TTL:
            return _cache["payload"]
    payload = collect_all()
    with _lock:
        _cache["payload"] = payload
        _cache["ts"] = time.time()
    return payload


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html", "/dashboard.html"):
            try:
                with open(DASHBOARD, "r", encoding="utf-8") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except FileNotFoundError:
                self._send(404, "dashboard.html 未找到", "text/plain; charset=utf-8")
        elif path == "/api/news":
            force = "force=1" in self.path
            try:
                payload = get_payload(force=force)
                self._send(200, json.dumps(payload, ensure_ascii=False), "application/json; charset=utf-8")
            except Exception as e:
                self._send(500, json.dumps({"error": str(e)}), "application/json; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")


def local_ips():
    """列出本机可用于局域网访问的 IPv4 地址。"""
    ips = []
    try:
        import socket
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def main():
    port = 8899
    host = "0.0.0.0"          # 监听所有网卡，允许局域网访问
    args = [a for a in sys.argv[1:]]
    if "--local-only" in args:
        host = "127.0.0.1"    # 仅本机可访问
        args.remove("--local-only")
    if args:
        try:
            port = int(args[0])
        except ValueError:
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    print("=" * 56)
    print("  媒体日更看板已启动")
    print("=" * 56)
    print(f"  本机访问：      http://127.0.0.1:{port}")
    ips = local_ips()
    if host == "0.0.0.0" and ips:
        print("  局域网访问（同一 WiFi/网络下的其它设备）：")
        for ip in ips:
            print(f"                  http://{ip}:{port}")
    elif host == "0.0.0.0":
        print("  局域网访问：未检测到局域网 IP（可能未联网）")
    else:
        print("  （当前为仅本机模式）")
    print(f"  共 {len(CFG['sources'])} 个媒体源")
    print("  按 Ctrl+C 停止")
    print("=" * 56)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
        server.shutdown()


if __name__ == "__main__":
    main()
