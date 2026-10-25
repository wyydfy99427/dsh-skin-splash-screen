"""_env.py — 环境解析。所有"这台机器上东西在哪"的问题都只在这里回答。

为什么单独一个模块：脚本被拷到新项目、被发布到别人的机器上时，
任何写死的绝对路径都会变成 ImportError 或静默用错文件。
这里只做一件事：给定需求，返回一个能用的路径，否则抛带修法的错误。

优先级统一是：环境变量 → 系统/上游自带 → 常见位置 → 失败并说清楚怎么解决。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


class MissingTool(RuntimeError):
    pass


# ---------------------------------------------------------------- ffmpeg

def ffmpeg() -> str:
    """ffmpeg 可执行文件。

    1. $FFMPEG
    2. PATH 里的 ffmpeg
    3. 项目内 .dsh/bin/ffmpeg.exe（本 Harness 的捆绑版）
    """
    env = os.environ.get("FFMPEG")
    if env and os.path.exists(env):
        return env
    found = shutil.which("ffmpeg")
    if found:
        return found
    bundled = os.path.join(ROOT, ".dsh", "bin", "ffmpeg.exe")
    if os.path.exists(bundled):
        return bundled
    raise MissingTool(
        "找不到 ffmpeg。三选一：\n"
        "  - 装一个并放进 PATH（winget install Gyan.FFmpeg）\n"
        "  - 设置环境变量 FFMPEG=<ffmpeg.exe 全路径>\n"
        "  - 把 ffmpeg 放到 <项目>/.dsh/bin/ffmpeg.exe"
    )


def ffprobe() -> str:
    env = os.environ.get("FFPROBE")
    if env and os.path.exists(env):
        return env
    found = shutil.which("ffprobe")
    if found:
        return found
    guess = os.path.join(os.path.dirname(ffmpeg()), "ffprobe.exe")
    if os.path.exists(guess):
        return guess
    guess = os.path.join(os.path.dirname(ffmpeg()), "ffprobe")
    if os.path.exists(guess):
        return guess
    raise MissingTool("找不到 ffprobe（通常与 ffmpeg 同目录）。设置 FFPROBE=<全路径>。")


# ---------------------------------------------------------------- chromium

def chrome() -> str:
    """给 playwright 用的 Chromium。

    1. $CHROME
    2. playwright 自己登记的浏览器（最可靠：版本跟着 playwright 走）
    3. ms-playwright 缓存目录里最新的一个
    """
    env = os.environ.get("CHROME")
    if env and os.path.exists(env):
        return env

    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        with sync_playwright() as p:
            path = p.chromium.executable_path
        if path and os.path.exists(path):
            return path
    except Exception:
        pass

    base = os.environ.get("LOCALAPPDATA", "")
    if base:
        cache = os.path.join(base, "ms-playwright")
        if os.path.isdir(cache):
            hits = []
            for name in os.listdir(cache):
                if not name.startswith("chromium-"):
                    continue
                for rel in ("chrome-win64/chrome.exe", "chrome-win/chrome.exe",
                            "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
                            "chrome-linux/chrome"):
                    cand = os.path.join(cache, name, rel)
                    if os.path.exists(cand):
                        hits.append(cand)
            if hits:
                return sorted(hits)[-1]

    raise MissingTool(
        "找不到 Chromium。跑一次：python -m playwright install chromium\n"
        "或设置 CHROME=<浏览器可执行文件全路径>。"
    )


# ---------------------------------------------------------------- app.asar

def live_asar() -> str:
    """正在运行的那个应用的 resources/app.asar。

    1. $DSH_APP_ASAR
    2. 复用 tools/_app.ps1 的解析（沿进程祖先找，不写死路径）
    """
    env = os.environ.get("DSH_APP_ASAR")
    if env and os.path.exists(env):
        return env

    helper = os.path.join(HERE, "_app.ps1")
    if os.path.exists(helper) and sys.platform == "win32":
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if ps:
            cmd = (f". '{helper}'; try {{ Resolve-LiveAsar }} "
                   f"catch {{ [Console]::Error.WriteLine($_.Exception.Message); exit 9 }}")
            proc = subprocess.run([ps, "-NoProfile", "-ExecutionPolicy", "Bypass",
                                   "-Command", cmd],
                                  capture_output=True, text=True)
            out = (proc.stdout or "").strip().splitlines()
            if out:
                cand = out[-1].strip()
                if os.path.exists(cand):
                    return cand

    raise MissingTool(
        "定位不到应用的 app.asar。设置环境变量 DSH_APP_ASAR=<...>/resources/app.asar，\n"
        "或确认目标应用正在运行（解析器会沿进程祖先查找）。"
    )


# ---------------------------------------------------------------- misc

def python_with_playwright() -> str:
    """当前解释器是否具备 playwright；没有就返回提示字符串。"""
    try:
        import playwright  # noqa: F401
        return sys.executable
    except Exception:
        return ""


def report() -> int:
    """doctor：逐项打印可用性。返回 0 表示全部可用。"""
    rows = []
    ok = True

    def probe(name, fn, hint):
        nonlocal ok
        try:
            val = fn()
            rows.append(("OK", name, val))
        except Exception as exc:
            ok = False
            msg = str(exc).splitlines()[0]
            rows.append(("MISS", name, msg or hint))

    probe("python", lambda: f"{sys.version.split()[0]} ({sys.executable})", "")
    probe("numpy", lambda: __import__("numpy").__version__, "pip install numpy")
    probe("pillow", lambda: __import__("PIL").__version__, "pip install pillow")
    probe("playwright", lambda: playwright_version(), "pip install playwright")
    probe("chromium", chrome, "")
    probe("ffmpeg", ffmpeg, "")
    probe("ffprobe", ffprobe, "")
    probe("node", lambda: shutil.which("node") or (_ for _ in ()).throw(MissingTool("装 Node.js")), "")
    probe("app.asar", live_asar, "只在要装机时才需要")

    width = max(len(r[1]) for r in rows)
    for status, name, detail in rows:
        print(f"[{status:4}] {name.ljust(width)}  {detail}")
    if not ok:
        print("\n有缺项。上面每一行的后半段就是修法。")
        print("装完再跑一次：python bin/doctor.py")
    else:
        print("\n环境齐了。下一步：python bin/preflight.py <项目>")
    return 0 if ok else 1


def playwright_version() -> str:
    import importlib.metadata as md
    return md.version("playwright")
