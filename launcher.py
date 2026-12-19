#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
launcher.py —— 媒体日更看板 · 打包版启动入口

双击 exe 后：
  1) 首次运行会把它旁边没有的 config.json 从内置资源释放出来（方便自定义媒体源）
  2) 启动本地看板服务（默认 8899，被占用自动顺延）
  3) 自动打开浏览器；关闭窗口即停止

打包时 dashboard.html / config.json 内嵌进 exe，因此拷到别的电脑
只需这一个 exe 文件即可运行，无需装 Python 或任何依赖。
"""

import os
import shutil
import socket
import sys
import threading
import time
import webbrowser

FROZEN = getattr(sys, "frozen", False)
# 打包后：内嵌资源在 sys._MEIPASS；源码运行：脚本目录
BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__))) if FROZEN \
    else os.path.dirname(os.path.abspath(__file__))
# 工作目录：exe 所在目录（放日志、允许用户改配置）；源码运行同 BUNDLE
WORK = os.path.dirname(sys.executable) if FROZEN else BUNDLE

sys.path.insert(0, BUNDLE)


def release_config():
    """首次运行把内置 config.json 释放到工作目录，之后用户可自由编辑。"""
    dst = os.path.join(WORK, "config.json")
    if os.path.exists(dst):
        return dst
    src = os.path.join(BUNDLE, "config.json")
    if os.path.exists(src) and os.path.abspath(src) != os.path.abspath(dst):
        try:
            shutil.copyfile(src, dst)
            print(f"  已生成配置文件：{dst}")
            print("  （可编辑它来增删媒体源）")
        except Exception:
            pass
    return dst


CFG_PATH = release_config()

# 让 monitor/server 用工作目录下的 config.json
import monitor as M  # noqa: E402
if os.path.exists(CFG_PATH):
    M.CONFIG_PATH = CFG_PATH

import server as S  # noqa: E402


def pick_port(start=8899, tries=30):
    for p in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("0.0.0.0", p))
                return p
            except OSError:
                continue
    return start


def open_browser_later(url, delay=1.0):
    def _go():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass
    threading.Thread(target=_go, daemon=True).start()


def main():
    port = pick_port()
    for a in sys.argv[1:]:
        if a.isdigit():
            port = int(a)

    url = f"http://127.0.0.1:{port}"

    print("=" * 58)
    print("  媒体日更看板")
    print("=" * 58)
    print(f"  本机访问：      {url}")
    print("  局域网访问（同一 WiFi 下的手机 / 其它电脑）：")
    ips = S.local_ips()
    if ips:
        for ip in ips:
            print(f"                  http://{ip}:{port}")
    else:
        print("                  （未检测到局域网 IP，可能未联网）")
    print(f"  共 {len(S.CFG['sources'])} 个媒体源")
    print("  浏览器会自动打开；关闭此窗口即停止服务")
    print("=" * 58)

    open_browser_later(url)

    from http.server import ThreadingHTTPServer
    httpd = ThreadingHTTPServer(("0.0.0.0", port), S.Handler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
        httpd.shutdown()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        try:
            input("\n启动出错，按回车键关闭…")
        except Exception:
            pass
        sys.exit(1)
