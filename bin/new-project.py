#!/usr/bin/env python3
"""new-project.py — 从脚手架派生一个新项目。

    python bin/new-project.py <目标目录> --name "..." [--app-name "..."]

做的事：
  1. 建标准目录树；
  2. 从 templates/ 拷 intake.md / director-script.md / direction-approved.md / project.json 并填好名字与日期；
  3. 把 tools/ 下的通用脚本拷过去（不拷 example/）；
  4. 写 project/sources.md 空模板；
  5. 跑一次 preflight，告诉你"下一个要过的门是什么"。

不猜需求：所有"用户想要什么"的问题都留给 intake.md，由访谈回答。
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

DIRS = [
    "project",
    "assets/raw",
    "assets/build",
    "assets/audio",
    "assets/fonts",
    "assets/preview",
    "design-demos",
    "render/frames",
    "render/verify",
    "tools",
    "bin",
    "build",
    "docs",
]

TOOL_FILES = [
    # 环境解析：其它脚本都 import 它，必须一起拷，否则新项目一跑就 ImportError
    "_env.py",
    # 环境探测
    "probe_autoplay.py", "shot.py", "audit.py",
    # 门控与验收
    "acceptance.py", "bgcheck.py", "seam.py", "check_audio_auto.py",
    # 成片
    "render_demo.py", "verify_v2.py",
    # 音频
    "make_sfx.py", "build_bgm_full.py", "mix_audio.py",
    "layerdiag.py", "satsweep.py",
    # 页面与装机
    "build_inline.py", "build_plugin.py", "build_boot_page.py",
    "repack_asar.py", "install_asar.ps1", "apply-install.ps1", "_app.ps1",
    # 更新后重装：DSH 每次更新都会把 app.asar 换回原版，refresh 是那条一键恢复路
    "refresh.py",
    "asar.js", "asarinfo.js",
    # 自测
    "test_plugin.py", "test_boot_page.py", "test_occlusion.py",
]

SOURCES_STUB = """# 素材来源台账

每个素材一行。**官方版权图必须写明"自用可以，分发有风险"并告知用户。**

| 文件 | 本地路径 | 来源 URL | 版权/许可 | 下载日期 | 用途 |
|---|---|---|---|---|---|
| | | | | | |

## 搜索失败记录

用公开检索找不到合适素材时，在这里写清**试过哪些域、返回了什么**，而不是静默换方案。

| 日期 | 目标 | 试过的域 | 结果 |
|---|---|---|---|
| | | | |
"""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="项目目录（将在此创建）")
    ap.add_argument("--name", required=True, help="项目名，例：守岸人 × DeepSeek Harness")
    ap.add_argument("--app-name", default="", help="目标应用显示名，例：DeepSeek Harness")
    ap.add_argument("--force", action="store_true", help="目标目录非空时仍然写入")
    args = ap.parse_args(argv)

    target = os.path.abspath(args.target)
    if os.path.isdir(target) and os.listdir(target) and not args.force:
        print(f"target is not empty: {target}  (use --force)", file=sys.stderr)
        return 2

    for d in DIRS:
        os.makedirs(os.path.join(target, d), exist_ok=True)

    today = dt.date.today().isoformat()

    # ---- project.json
    with open(os.path.join(ROOT, "templates", "project.json"), encoding="utf-8") as fh:
        pj = json.load(fh)
    pj["name"] = args.name
    pj["created"] = today
    with open(os.path.join(target, "project.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(pj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    # ---- templates → project files
    def copy_tpl(src_name: str, dst_rel: str, replacements: dict[str, str]) -> None:
        src = os.path.join(ROOT, "templates", src_name)
        dst = os.path.join(target, dst_rel)
        with open(src, encoding="utf-8") as fh:
            text = fh.read()
        for a, b in replacements.items():
            text = text.replace(a, b)
        with open(dst, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    copy_tpl("intake.md", os.path.join("project", "intake.md"),
             {"目标应用**：____________________（例：DeepSeek Harness 桌面版）":
              f"目标应用**：{args.app_name or '____________________'}"})
    copy_tpl("director-script.md", "导演稿.md", {})
    copy_tpl("direction-approved.md", "direction-approved.md", {})

    # 导演稿同时留一份英文名，方便不认识中文的工具找到
    shutil.copyfile(os.path.join(target, "导演稿.md"),
                    os.path.join(target, "director-script.md"))

    with open(os.path.join(target, "project", "sources.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(SOURCES_STUB)

    # ---- bin：门与环境体检也要跟着项目走，否则换机器就没有门槛了
    for name in ("preflight.py", "doctor.py"):
        src = os.path.join(HERE, name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(target, "bin", name))

    # ---- tools
    copied, missing = [], []
    for name in TOOL_FILES:
        src = os.path.join(ROOT, "tools", name)
        if os.path.exists(src):
            shutil.copyfile(src, os.path.join(target, "tools", name))
            copied.append(name)
        else:
            missing.append(name)

    # ---- README
    with open(os.path.join(target, "README.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"""# {args.name}

由 `dsh-skin-splash-screen` 脚手架派生（{today}）。

## 现在第一步做什么

填 `project/intake.md`。**在它填满之前不要写代码、不要下素材、不要联网搜。**
填完（或边填边）跑：

```bash
python bin/preflight.py .            # 会告诉你下一个要过的门
```

## 阶段

| 阶段 | 产出 | 门 |
|---|---|---|
| 1 访谈 | `project/intake.md` | 必答项无空缺 |
| 2 素材 | `assets/raw/`、`project/sources.md` | 来源与版权已记 |
| 3 三方向 | `design-demos/board_A|B|C.png` | 用户选定 |
| 4 规格 | `导演稿.md`、`direction-approved.md` | 原话已记 |
| 5 实现 | `boot.src.html` → `boot.html` | 构建链跑通 |
| 6 验收 | `render/verify/` | 七类验收全达标 |
| 7 集成 | 插件 / asar | 备份+日志+可回滚 |

## 目录

```
project/        intake.md, sources.md, project.json 之外的记录
assets/raw/     原始素材（不要改）
assets/build/   处理后的素材（plate/edges/logo/fonts）
design-demos/   三方向板与预览
render/         帧序列、成片、验收记录
tools/          通用脚本
build/          打包产物、asar 备份、安装日志
docs/           本次项目的补充说明
```

## 工具

见 `tools/README.md`。工具都从本环境的 shell 里自动探测路径，不硬编码机器。
""")

    # ---- tools/README.md（从主仓拷一份，注明本地版本）
    troot = os.path.join(ROOT, "tools", "README.md")
    if os.path.exists(troot):
        shutil.copyfile(troot, os.path.join(target, "tools", "README.md"))

    print(f"created {target}")
    print(f"  tools copied : {len(copied)}")
    if missing:
        print(f"  tools missing: {', '.join(missing)}")
    print()
    print("next:")
    print("  1) 填 project/intake.md")
    print("  2) python bin/preflight.py .")

    # 顺手跑一次，把"下一个门"直接打出来
    pre = os.path.join(ROOT, "bin", "preflight.py")
    if os.path.exists(pre):
        print()
        subprocess.run([sys.executable, pre, target, "--init"], cwd=target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
