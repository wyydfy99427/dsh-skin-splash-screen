#!/usr/bin/env python3
"""preflight.py — 开工/装机前的门。

用法:
    python bin/preflight.py <项目目录>              # 检查"下一个阶段"能不能进
    python bin/preflight.py <项目目录> --stage build # 检查指定阶段
    python bin/preflight.py <项目目录> --all         # 列出所有阶段的通过状态

退出码 0 = 全通过；非 0 = 有阻塞项（会打印为什么、怎么修）。

设计原则：只读、不修改任何文件；判定必须能从文件内容复算出来，而不是读一个"我完成了"的布尔值。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

# Windows 控制台默认是 GBK，中文会变乱码。这里强制 UTF-8，再不行就退化成 ASCII。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

STAGES = ["intake", "materials", "directions", "approved", "build", "verify", "install", "done"]

REQUIRED_INTAKE = [
    "目标应用",
    "最终形态",
    "观看窗口",
    "时长上限",
    "主素材",
    "应用方 logo",
    "音乐",
    "参考片",
    "使用范围",
    "画面主体",
    "情绪",
    "动态手法",
    "文案",
    "允许改应用本体文件吗",
    "可以重启",
    "交付物",
    "声音策略",
]

UNDERSCORE = re.compile(r"_{3,}")


class Check:
    def __init__(self, name: str):
        self.name = name
        self.problems: list[str] = []
        self.notes: list[str] = []

    def fail(self, msg: str) -> None:
        self.problems.append(msg)

    def ok(self) -> bool:
        return not self.problems

    def report(self) -> str:
        head = f"[{'PASS' if self.ok() else 'BLOCKED'}] {self.name}"
        lines = [head]
        lines += [f"    ! {p}" for p in self.problems]
        lines += [f"    - {n}" for n in self.notes]
        return "\n".join(lines)


def read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def stage_dirs(root: str) -> None:
    for sub in ("project", "assets/raw", "assets/build", "assets/audio",
                "assets/fonts", "design-demos", "render", "tools", "build"):
        os.makedirs(os.path.join(root, sub), exist_ok=True)


# ---------------------------------------------------------------- checks

def check_project(root: str) -> Check:
    c = Check("项目骨架")
    pj = os.path.join(root, "project.json")
    if not os.path.exists(pj):
        c.fail("缺 project.json（用 bin/new-project.py 生成）")
        return c
    try:
        json.loads(read(pj))
    except json.JSONDecodeError as exc:
        c.fail(f"project.json 不是合法 JSON：{exc}")
    for sub in ("project", "assets/raw", "assets/build", "design-demos", "render", "tools"):
        if not os.path.isdir(os.path.join(root, sub)):
            c.fail(f"缺目录 {sub}/")
    return c


def check_intake(root: str) -> Check:
    c = Check("R1 需求访谈（intake.md）")
    path = os.path.join(root, "project", "intake.md")
    if not os.path.exists(path):
        c.fail("缺 project/intake.md")
        return c
    text = read(path)
    if not text.strip():
        c.fail("intake.md 是空的")
        return c

    if "☑ 是" not in text and "有修正" not in text:
        c.fail("第 0 节「复述确认」未勾选 —— 先让用户确认你理解对了需求")

    lines = text.splitlines()

    def block_for(label: str) -> list[str]:
        """返回该必答项所占的整块（标题行 + 其下的子选项行）。"""
        for i, line in enumerate(lines):
            if label in line:
                out = [line]
                for nxt in lines[i + 1:i + 7]:
                    if not nxt.strip():
                        break
                    if nxt.lstrip().startswith(("**", "---", "#")):
                        break
                    out.append(nxt)
                return out
        return []

    def filled(block: list[str]) -> bool:
        """判断这一项到底填没有。

        模板里的"空"只有两种形态：连续下划线的填空、以及一个都没勾的复选框。
        真实回答不会带这两种痕迹，所以：
          - 还有 3 个以上连续下划线 -> 没填（填空还在）
          - 有 ☐ 且没有任何 ☑      -> 没填（选项没选）
        """
        body = "\n".join(block)
        if UNDERSCORE.search(body):
            return False
        if "☐" in body and "☑" not in body:
            return False
        stripped = re.sub(r"[☐☑\s|/、，。：:（）()\[\]**《》\-—]", "", body)
        return len(stripped) >= 3

    for label in REQUIRED_INTAKE:
        if label not in text:
            c.fail(f"缺必答项：{label}")
            continue
        block = block_for(label)
        if not filled(block):
            c.fail(f"必答项未填：{label}")
    c.notes.append(f"必答项 {len(REQUIRED_INTAKE)} 条")
    return c


def check_materials(root: str) -> Check:
    c = Check("R3 素材与版权（sources.md）")
    path = os.path.join(root, "project", "sources.md")
    if not os.path.exists(path):
        c.fail("缺 project/sources.md（每个素材记：路径/来源 URL/版权状态/下载日期）")
        return c
    text = read(path)
    if "http" not in text and "file" not in text.lower() and "本地" not in text:
        c.fail("sources.md 里没有任何来源记录")
    if "版权" not in text and "许可" not in text:
        c.fail("sources.md 未写版权/许可状态（官方版权图必须告知用户分发风险）")
    raw = os.path.join(root, "assets", "raw")
    if os.path.isdir(raw):
        n = len([f for f in os.listdir(raw) if not f.startswith(".")])
        if n == 0:
            c.fail("assets/raw/ 是空的 —— 素材没落地")
        else:
            c.notes.append(f"assets/raw/ 有 {n} 个文件")
    return c


def check_directions(root: str) -> Check:
    c = Check("R4 三方向门（board + preview）")
    d = os.path.join(root, "design-demos")
    if not os.path.isdir(d):
        c.fail("缺 design-demos/")
        return c
    for tag in "ABC":
        board = [f for f in os.listdir(d) if f.lower().startswith(f"board_{tag.lower()}")]
        prev = [f for f in os.listdir(d) if f.lower().startswith(f"preview_{tag.lower()}")]
        if not board:
            c.fail(f"缺方向 {tag} 的方向板（board_{tag}.png）")
        if not prev:
            c.fail(f"缺方向 {tag} 的预览（preview_{tag}.mp4）")
    return c


def check_approved(root: str) -> Check:
    c = Check("R5 方向确认 + 导演稿")
    ap = os.path.join(root, "direction-approved.md")
    if not os.path.exists(ap):
        c.fail("缺 direction-approved.md（必须逐字记录用户的选择原话）")
    else:
        text = read(ap)
        if not re.search(r"m\d{4,}", text):
            c.fail("direction-approved.md 没有消息引用（mNNNNN）—— 原话必须可追溯")
        if "☑" not in text:
            c.fail("direction-approved.md 的 gate 清单未勾选")
    ds = None
    for name in ("导演稿.md", "director-script.md"):
        p = os.path.join(root, name)
        if os.path.exists(p):
            ds = p
            break
    if ds is None:
        c.fail("缺导演稿（导演稿.md 或 director-script.md）")
    else:
        text = read(ds)
        for need in ("分镜", "校准常量", "验收"):
            if need not in text:
                c.fail(f"导演稿缺「{need}」章节")
        if UNDERSCORE.search(text) and text.count("___") > 20:
            c.fail("导演稿还有大量未填的空格")
    return c


def check_build(root: str) -> Check:
    c = Check("R7 构建链产物")
    src = os.path.join(root, "boot.src.html")
    out = os.path.join(root, "boot.html")
    if not os.path.exists(src):
        c.fail("缺 boot.src.html")
    if not os.path.exists(out):
        c.fail("缺 boot.html（跑 build_inline）")
    if os.path.exists(src) and os.path.exists(out):
        if os.path.getmtime(out) < os.path.getmtime(src):
            c.fail("boot.html 比 boot.src.html 旧 —— 改了源没重建（真实事故，见 06-lessons）")
        else:
            c.notes.append(f"boot.html {os.path.getsize(out) / 1e6:.2f} MB")
        text = read(out)
        if "data:" not in text:
            c.fail("boot.html 里没有内嵌资源（data: URI），可能还是非内嵌版")
    return c


def check_verify(root: str) -> Check:
    c = Check("验收记录")
    vd = os.path.join(root, "render", "verify")
    if not os.path.isdir(vd):
        c.fail("缺 render/verify/（验收脚本应把数字写到这里）")
        return c
    logs = [f for f in os.listdir(vd) if f.endswith((".json", ".txt"))]
    if not logs:
        c.fail("render/verify/ 里没有验收结果文件")
    else:
        c.notes.append(f"验收记录 {len(logs)} 份：" + ", ".join(sorted(logs)[:6]))
    return c


def check_install(root: str) -> Check:
    c = Check("R9 装机安全")
    bdir = os.path.join(root, "build", "asar-backup")
    if not os.path.isdir(bdir) or not os.listdir(bdir):
        c.fail("缺 build/asar-backup/ 备份 —— 没有回滚路径不许装机")
    log = os.path.join(root, "build", "install-log.txt")
    if not os.path.exists(log):
        c.fail("缺 build/install-log.txt（每一步都要有时间戳+动作+结果）")
    else:
        text = read(log)
        if "verified" not in text.lower():
            c.fail("install-log.txt 里没有校验成功的记录")
        if "fail" in text.lower() or "error" in text.lower():
            c.notes.append("日志里出现过 error/fail，请确认是否已恢复")
    return c


CHECKS = {
    "intake": check_intake,
    "materials": check_materials,
    "directions": check_directions,
    "approved": check_approved,
    "build": check_build,
    "verify": check_verify,
    "install": check_install,
}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="开工/装机前的门")
    ap.add_argument("project", help="项目目录")
    ap.add_argument("--stage", choices=[s for s in STAGES if s in CHECKS], help="只检查某一阶段")
    ap.add_argument("--all", action="store_true", help="列出全部阶段状态")
    ap.add_argument("--init", action="store_true", help="首次运行：补建标准目录")
    args = ap.parse_args(argv)

    root = os.path.abspath(args.project)
    if not os.path.isdir(root):
        print(f"no such project: {root}", file=sys.stderr)
        return 2
    if args.init:
        stage_dirs(root)

    base = check_project(root)

    if args.all:
        print(base.report())
        failed = 0
        for stage in STAGES:
            fn = CHECKS.get(stage)
            if fn is None:
                continue
            chk = fn(root)
            print(chk.report())
            failed += 0 if chk.ok() else 1
        return 1 if (failed or not base.ok()) else 0

    if args.stage:
        chk = CHECKS[args.stage](root)
        print(base.report())
        print(chk.report())
        return 0 if (chk.ok() and base.ok()) else 1

    # 默认：找出第一个未通过的阶段并只报它
    print(base.report())
    if not base.ok():
        print("\n先修项目骨架，再看阶段。")
        return 1
    for stage in STAGES:
        fn = CHECKS.get(stage)
        if fn is None:
            continue
        chk = fn(root)
        if not chk.ok():
            print(chk.report())
            print(f"\n下一个要过的门是 {stage}。修好上面这些再来。")
            return 1
    print("all gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
