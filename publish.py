#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
publish.py — 抓取最新稿件并发布到 GitHub Pages（固定网址不变）

用法:
    python publish.py              # 抓取 + 发布
    python publish.py --no-build   # 只发布会 docs/ 里已有的内容

发布原理:
    本机 git https 推送通道不通（Connection reset），因此走 GitHub Contents API
    （gh api -X PUT .../contents/<path>），逐个文件上传，需要带上旧文件 sha。
"""
import base64
import json
import os
import subprocess
import sys

# 无控制台/计划任务环境下 stdout 可能是 GBK，中文输出会 UnicodeEncodeError
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = "tangtang769/media-dashboard"
BRANCH = "main"
PAGES_URL = "https://tangtang769.github.io/media-dashboard/"
# 需要发布的文件（相对仓库根路径）
FILES = ["docs/index.html", "docs/data.json"]


def run(cmd, **kw):
    """执行命令并返回 (returncode, stdout, stderr)"""
    p = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, **kw)
    out = p.stdout.decode("utf-8", "ignore")
    err = p.stderr.decode("utf-8", "ignore")
    return p.returncode, out, err


def gh_api(args, input_data=None):
    """调用 gh api，返回解析后的 JSON（失败返回 None）"""
    cmd = ["gh", "api"] + args
    p = subprocess.run(
        cmd,
        input=json.dumps(input_data).encode("utf-8") if input_data is not None else None,
        capture_output=True,
    )
    if p.returncode != 0:
        return None, p.stderr.decode("utf-8", "ignore")
    txt = p.stdout.decode("utf-8", "ignore").strip()
    if not txt:
        return {}, ""
    try:
        return json.loads(txt), ""
    except json.JSONDecodeError:
        return {"_raw": txt}, ""


def get_sha(path):
    """取远端文件 sha；文件不存在返回 None"""
    data, err = gh_api([f"repos/{REPO}/contents/{path}"])
    if data is None:
        return None
    if isinstance(data, dict):
        sha = data.get("sha")
        # 文件不存在时会返回 {"message": "Not Found", ...}
        return sha if isinstance(sha, str) else None
    return None


def upload(path):
    """上传单个文件到仓库，返回 (ok, msg)"""
    local = os.path.join(ROOT, path.replace("/", os.sep))
    if not os.path.exists(local):
        return False, f"本地文件不存在: {local}"

    with open(local, "rb") as f:
        content_b64 = base64.b64encode(f.read()).decode("ascii")

    sha = get_sha(path)
    body = {
        "message": f"auto update {os.path.basename(path)}",
        "content": content_b64,
        "branch": BRANCH,
    }
    if sha:
        body["sha"] = sha

    data, err = gh_api(
        ["-X", "PUT", f"repos/{REPO}/contents/{path}", "--input", "-"],
        input_data=body,
    )
    if data is None:
        return False, err.strip()[:300]
    if isinstance(data, dict) and data.get("content"):
        commit = (data.get("commit") or {}).get("sha", "")[:8]
        return True, f"commit {commit}"
    return False, json.dumps(data, ensure_ascii=False)[:300]


def build():
    """运行 build_static.py 重新抓取"""
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    code, out, err = run(
        [sys.executable, os.path.join(ROOT, "build_static.py")],
        cwd=ROOT, env=env,
    )
    tail = (out or err).strip().splitlines()
    for line in tail[-4:]:
        print("   " + line)
    return code == 0


def main():
    do_build = "--no-build" not in sys.argv

    if do_build:
        print("[1/2] 抓取最新稿件 ...")
        if not build():
            print("  ! 构建失败，终止发布")
            return 1
    else:
        print("[1/2] 跳过抓取（--no-build）")

    print("[2/2] 发布到 GitHub ...")
    all_ok = True
    for path in FILES:
        ok, msg = upload(path)
        print(f"   {'OK  ' if ok else 'FAIL'} {path}  {msg}")
        all_ok = all_ok and ok

    print()
    if all_ok:
        print("发布成功。网址（固定不变）：")
        print("  " + PAGES_URL)
        print("  Pages 重建约需 1-2 分钟，稍后刷新即可看到最新内容。")
        return 0
    print("部分文件发布失败，请看上面的 FAIL 行。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
