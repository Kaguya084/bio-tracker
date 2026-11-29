#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
离线答辩引擎一键安装（换设备/换电脑时用）

作用：下载 PyScript + Pyodide 到本地 vendor/py-v2/，并打两个补丁：
  1. core-7nKZylPm.js 里硬编码的 Pyodide CDN 地址 → 本地绝对路径
  2. core.js 的 import 保持指向打包后的 core 文件

用法（在项目根目录）：
    python tools/setup_offline_engine.py

前提：本机有网络（下载用）；下载完的引擎本身完全离线可用。
注意：vendor/py-v2/ 在 .gitignore 里，不会上传 git，所以每台设备都要跑一次。
"""
import os
import sys
import urllib.request

PY_VER = "2026.7.3"
PYODIDE_VER = "0.28.0"
PS_BASE = f"https://pyscript.net/releases/{PY_VER}/"
PD_BASE = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VER}/full/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "vendor", "py-v2")
PD_OUT = os.path.join(OUT, "pyodide")

# PyScript core 文件（core-7nKZylPm.js 是 core.js 实际 import 的打包文件）
PS_FILES = [
    "core.js", "core-7nKZylPm.js", "core.css",
    "codemirror-DEwTncU0.js", "codemirror_commands-7WzQPAvy.js",
    "codemirror_lang-python-0Uzjxlfw.js", "codemirror_language-hp5FIdgW.js",
    "codemirror_state-bz5DyDhY.js", "codemirror_view-B9awT57h.js",
    "deprecations-manager-UP6tbwFz.js", "donkey-e7O5G-23.js", "error-rn9rvhrW.js",
    "py-editor-CkR6M58-.js", "py-game-Db5sMM1q.js", "py-terminal-DywECqks.js",
    "pyodide_graph-Ci-wK1d9.js", "toml-V4Savzlc.js", "zip-DQom9hVx.js",
]
# Pyodide 核心（wasm 8.6MB + stdlib 2.4MB 是大头）
PD_FILES = [
    "pyodide.mjs", "pyodide-lock.json", "pyodide.asm.js",
    "pyodide.asm.wasm", "python_stdlib.zip",
]

CDN_OLD = "`https://cdn.jsdelivr.net/pyodide/v${e}/full/pyodide.mjs`"
CDN_NEW = "`/vendor/py-v2/pyodide/pyodide.mjs`"


def download(url, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        print(f"  跳过（已存在）: {os.path.basename(dest)}")
        return
    print(f"  下载: {os.path.basename(dest)} ...", end=" ", flush=True)
    try:
        urllib.request.urlretrieve(url, dest)
        print(f"{os.path.getsize(dest):,} bytes")
    except Exception as e:
        print(f"失败: {e}")
        raise


def main():
    print("=" * 50)
    print("离线答辩引擎安装 → vendor/py-v2/")
    print("=" * 50)
    os.makedirs(PD_OUT, exist_ok=True)

    print("\n[1/3] 下载 PyScript core ...")
    for f in PS_FILES:
        download(PS_BASE + f, os.path.join(OUT, f))

    print("\n[2/3] 下载 Pyodide ...")
    for f in PD_FILES:
        download(PD_BASE + f, os.path.join(PD_OUT, f))

    print("\n[3/3] 打补丁（CDN → 本地绝对路径）...")
    core = os.path.join(OUT, "core-7nKZylPm.js")
    with open(core, encoding="utf-8") as fh:
        text = fh.read()
    n = text.count(CDN_OLD)
    if n == 0:
        if CDN_NEW in text:
            print("  已是本地路径，无需补丁")
        else:
            print("  ⚠️ 未找到预期 CDN 地址，请检查 PyScript 版本是否变更")
            sys.exit(1)
    else:
        text = text.replace(CDN_OLD, CDN_NEW)
        with open(core, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"  已替换 {n} 处 CDN 地址")

    total = sum(os.path.getsize(os.path.join(dp, f))
                for dp, _, fs in os.walk(OUT) for f in fs)
    print("\n" + "=" * 50)
    print(f"完成！引擎目录: {OUT}")
    print(f"总大小: {total / 1024 / 1024:.1f} MB")
    print("\n下一步：双击『离线答辩启动.bat』，等状态条显示 6/6")
    print("=" * 50)


if __name__ == "__main__":
    main()
