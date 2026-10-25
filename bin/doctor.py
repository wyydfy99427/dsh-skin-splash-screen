#!/usr/bin/env python3
"""doctor.py — 这台机器能不能跑这套工具。

    python bin/doctor.py

逐项探测：python / numpy / pillow / playwright / chromium / ffmpeg / ffprobe / node / app.asar。
每一项缺失都会打印修法。全部可用时退出码为 0。

为什么值得单独一个命令：这套工具跨了四种运行时（Python、Node、浏览器、ffmpeg），
换一台机器第一次跑必然缺东西，而缺在哪往往报成难懂的 ImportError。
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import _env  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(_env.report())
