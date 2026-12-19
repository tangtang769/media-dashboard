#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_refresh.py —— 供 Windows 计划任务调用的自动刷新入口

做三件事：
  1) 调用 publish.py（抓取 → 生成 docs/ → 上传 GitHub Pages）
  2) 把每次运行的结果追加写入 logs/auto_refresh.log（便于排查）
  3) 失败时以非 0 退出码返回（计划任务可识别）

单独测试：python auto_refresh.py
"""

import os
import subprocess
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "logs")
LOG = os.path.join(LOG_DIR, "auto_refresh.log")
PY = sys.executable

# 计划任务/无控制台环境下 stdout 默认可能是 GBK，中文会触发 UnicodeEncodeError
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def log(line):
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line.rstrip() + "\n")


def main():
    t0 = datetime.now()
    log("=" * 60)
    log(f"[{t0:%Y-%m-%d %H:%M:%S}] 开始自动刷新")

    try:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        r = subprocess.run(
            [PY, os.path.join(HERE, "publish.py")],
            cwd=HERE, capture_output=True, timeout=600, env=env,
        )
        out = (r.stdout or b"").decode("utf-8", "ignore")
        err = (r.stderr or b"").decode("utf-8", "ignore")
        for line in out.strip().splitlines():
            log("  " + line)
        if r.returncode != 0:
            log("  STDERR: " + err.strip()[:800])
            log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 失败（退出码 {r.returncode}）")
            return 1
        log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 完成，用时 {int((datetime.now()-t0).total_seconds())}s")
        return 0
    except subprocess.TimeoutExpired:
        log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 超时（>10 分钟）")
        return 1
    except Exception as e:
        log(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 异常: {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
