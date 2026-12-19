#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
build_exe.py —— 把「媒体日更看板」打包成单文件 exe

产出：dist\媒体日更看板.exe
  拷到任何 Windows 电脑，双击即可运行，无需安装 Python。
  首次运行会在 exe 同目录生成 config.json（可自定义媒体源）。

用法：
  python build_exe.py            # 打包
  python build_exe.py --clean    # 打包前清理 build/dist 缓存
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "媒体日更看板"
ENTRY = os.path.join(HERE, "launcher.py")

# 需要内嵌进 exe 的文件（相对路径 → 打包后放在 exe 内部根目录）
DATAS = [
    ("dashboard.html", "."),
    ("config.json", "."),
]


def main():
    if "--clean" in sys.argv:
        import shutil
        for d in ("build", "dist"):
            p = os.path.join(HERE, d)
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
                print(f"已清理 {d}/")

    missing = [f for f, _ in DATAS if not os.path.exists(os.path.join(HERE, f))]
    if missing:
        print("缺少资源文件：" + ", ".join(missing))
        return 1

    sep = ";" if os.name == "nt" else ":"
    add_data = [f"{f}{sep}{d}" for f, d in DATAS]

    # lxml 由 PyInstaller 的 hook 自动收集，无需手动加 hidden-import
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",              # 单文件
        "--console",              # 保留控制台窗口（显示访问地址、便于停止）
        f"--name={APP_NAME}",
        f"--add-data={add_data[0]}",
    ]
    for d in add_data[1:]:
        cmd.append(f"--add-data={d}")
    # 排除明显用不到的大块，减小体积
    for mod in ("tkinter", "unittest", "pydoc", "doctest", "email.test"):
        cmd += ["--exclude-module", mod]
    cmd.append(ENTRY)

    print("开始打包 …")
    print("  " + " ".join(cmd))
    r = subprocess.run(cmd, cwd=HERE)
    if r.returncode != 0:
        print("打包失败。")
        return r.returncode

    exe = os.path.join(HERE, "dist", APP_NAME + ".exe")
    if os.path.exists(exe):
        size = os.path.getsize(exe) / 1024 / 1024
        print()
        print("打包成功！")
        print(f"  文件：{exe}")
        print(f"  大小：{size:.1f} MB")
        print(f"  运行：双击它（或命令行 {APP_NAME}.exe [端口]）")
        return 0
    print("未找到产物，请检查上方日志。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
