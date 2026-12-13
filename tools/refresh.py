"""refresh.py - re-attach the boot screen after a DeepSeek Harness update.

Every DSH update ships a pristine `app.asar`, which silently deletes the boot
screen: the archive is replaced wholesale, so the patched `dist/index.html`
goes with it. Re-adding it by hand means four steps whose failure modes are all
silent:

    1. notice the archive changed            -> people just see the plain splash
    2. re-anchor the expected digest         -> repack refuses (good) or you edit it wrong
    3. re-extract the new original index     -> the splash layer is spliced onto a stale one
    4. rebuild + repack + reinstall          -> forgetting a step leaves a half state

This script does all four, prints what it changed, and stops before installing
unless you ask it to. It never writes to the live archive without `--install`.

    python tools/refresh.py                 # report only, changes nothing
    python tools/refresh.py --build         # rebuild build/app.asar, still no install
    python tools/refresh.py --build --verify  # + prove the layer covers the window
    python tools/refresh.py --build --verify --install
    python tools/refresh.py --restore       # put the pre-patch archive back

Exit codes: 0 ok / unchanged, 1 problem, 2 needs a manual decision.

Why a script and not a doc: the update lands while you are not looking. The
recovery has to be one command that says yes or no, not a checklist nobody
re-reads three weeks later.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
BUILD = os.path.join(ROOT, "build")
REF = os.path.join(ROOT, "ref", "dsh")

PATCHED = os.path.join(BUILD, "dist_index.html")
STAGED = os.path.join(BUILD, "app.asar")
ORIGINAL = os.path.join(REF, "dist_index_orig.html")
SPLASH = os.path.join(ROOT, "boot.html")

TARGET = "dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist/index.html"
MARKER = "dsh-boot-complete"

sys.path.insert(0, TOOLS)
import _env  # noqa: E402


# ------------------------------------------------------------------ helpers

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_member(path: str, member: str) -> bytes:
    """Pull one file out of an asar without extracting anything else."""
    with open(path, "rb") as fh:
        blob = fh.read()
    _, pickle_size, _, json_len = struct.unpack("<4I", blob[:16])
    data_start = 8 + pickle_size
    header = json.loads(blob[16 : 16 + json_len].decode("utf-8").rstrip("\x00 "))
    node = header
    for part in member.split("/"):
        node = node["files"][part]
    off = data_start + int(node["offset"])
    return blob[off : off + int(node["size"])]


def current_expect() -> str:
    """The EXPECTED_SHA256 currently baked into repack_asar.py."""
    src = open(os.path.join(TOOLS, "repack_asar.py"), encoding="utf-8").read()
    hit = re.search(r'EXPECTED_SHA256\s*=\s*"([0-9a-f]{64})"', src)
    if not hit:
        raise SystemExit("could not read EXPECTED_SHA256 from repack_asar.py")
    return hit.group(1)


def set_expect(digest: str) -> None:
    path = os.path.join(TOOLS, "repack_asar.py")
    src = open(path, encoding="utf-8").read()
    src, n = re.subn(
        r'(EXPECTED_SHA256\s*=\s*")[0-9a-f]{64}(")',
        lambda m: m.group(1) + digest + m.group(2),
        src,
    )
    if n != 1:
        raise SystemExit(f"expected exactly one EXPECTED_SHA256 assignment, found {n}")
    open(path, "w", encoding="utf-8", newline="\n").write(src)


def run(cmd: list[str], label: str) -> int:
    print(f"\n--- {label}")
    print("    " + " ".join(cmd))
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    for line in (proc.stdout or "").splitlines():
        print("    " + line)
    for line in (proc.stderr or "").splitlines():
        print("    ! " + line)
    return proc.returncode


def py() -> str:
    return sys.executable


# ------------------------------------------------------------------ checks

def installed_covers(live: str) -> bool:
    """True when the live archive already carries the boot screen."""
    try:
        data = read_member(live, TARGET)
    except Exception as exc:
        print(f"    could not read {TARGET}: {exc}")
        return False
    return MARKER.encode() in data


def original_index_html(live: str) -> str:
    """The shipped index.html with the boot layer stripped back out.

    We used to keep a hand-dumped copy in ref/. That copy goes stale on every
    update and, if it is used, splices the new splash onto an old document --
    which is worse than no splash at all. So: read the archive we already have.

    build_boot_page.py splices by replacing the literal ``<body>`` with
    ``<body>`` + layer, so the inverse is exact: everything between ``<body>``
    and the layer's closing ``</script>`` is the injected block, and the
    original document resumes at the newline right after it. Stripping with a
    regex instead left one extra newline behind, which made the rebuilt page a
    different length from the shipped one on every re-run.
    """
    data = read_member(live, TARGET)
    html = data.decode("utf-8")
    if MARKER not in html:
        return html

    head, sep, rest = html.partition("<body>")
    close = "</script>"
    at = rest.find(close)
    if not at:
        raise SystemExit(
            "the live archive has a boot layer with no closing </script>; "
            "restore a pristine app.asar first (tools/refresh.py --restore)"
        )
    if "<style>" not in rest[:at] or "dsh-shorekeeper-boot" not in rest[:at]:
        raise SystemExit(
            "the boot layer in the live archive does not match the expected "
            "shape; restore a pristine app.asar first (tools/refresh.py --restore)"
        )
    # The snippet ends with "</script>\n", so the document resumes right after
    # that newline. Drop it or the rebuilt page is one byte longer than the
    # shipped one, and every re-run drifts by another byte.
    tail = rest[at + len(close):]
    if tail.startswith("\n"):
        tail = tail[1:]
    stripped = head + sep + tail
    if MARKER in stripped:
        raise SystemExit(
            "the stripped page still contains the boot marker; "
            "restore a pristine app.asar first (tools/refresh.py --restore)"
        )
    return stripped

def report(live: str) -> dict:
    digest = sha256_file(live)
    size = os.path.getsize(live)
    expect = current_expect()
    covered = installed_covers(live)
    return {
        "live": live,
        "size": size,
        "sha256": digest,
        "expect": expect,
        "matched": digest == expect,
        "covered": covered,
    }


def print_state(st: dict) -> None:
    print()
    print(f"live      {st['live']}")
    print(f"          {st['size']:,} B  {st['sha256']}")
    print(f"expected  {st['expect']}")
    if st["covered"]:
        print("state     boot screen installed")
    elif st["matched"]:
        print("state     pristine archive, boot screen MISSING (needs --build)")
    else:
        print("state     unknown archive (DSH was updated) -> re-anchoring")
    if os.path.exists(STAGED):
        print(f"staged    {os.path.getsize(STAGED):,} B  {sha256_file(STAGED)}")


def build(live: str) -> int:
    """Re-anchor, re-derive the original index, rebuild the page, repack."""
    # Check the cheap prerequisite before touching any recorded baseline.
    if not os.path.exists(SPLASH):
        print(f"\n  {SPLASH} is missing - build the splash first (build_inline.py)")
        return 1

    digest = sha256_file(live)

    # Only re-anchor when the archive is a genuine new build. If it already
    # carries the layer, it is *our own* output -- anchoring to it would record
    # the patched digest as "the pristine build", and the next real update would
    # look like a mismatch against a baseline that was never pristine.
    if installed_covers(live):
        print("\n--- keeping the recorded baseline (the archive is already patched)")
        print(f"    EXPECTED_SHA256 stays {current_expect()}")
        print(f"    live {digest} (our own output, not a baseline)")
    else:
        print("\n--- re-anchoring the expected digest")
        set_expect(digest)
        print(f"    EXPECTED_SHA256 <- {digest}")

    print("\n--- deriving the shipped index.html from the live archive")
    html = original_index_html(live)
    prev = ""
    if os.path.exists(ORIGINAL):
        prev = open(ORIGINAL, encoding="utf-8").read()
    if html == prev:
        print("    unchanged from ref/dsh/dist_index_orig.html")
    else:
        os.makedirs(REF, exist_ok=True)
        if prev:
            stamp = time.strftime("orig-%Y%m%d-%H%M%S")
            shutil.copyfile(ORIGINAL, os.path.join(REF, f"{stamp}.html"))
        open(ORIGINAL, "w", encoding="utf-8", newline="\n").write(html)
        print(f"    wrote {len(html):,} chars -> ref/dsh/dist_index_orig.html")

    rc = run([py(), os.path.join(TOOLS, "build_boot_page.py")], "rebuilding the patched index.html")
    if rc != 0:
        return rc

    rc = run(
        [py(), os.path.join(TOOLS, "repack_asar.py"), "--asar", live,
         "--expect", digest, "--out", STAGED],
        "repacking app.asar",
    )
    if rc != 0:
        return rc

    # Re-verify against the archive as it is *now*: an update mid-build would
    # make the staged file a patch for a build that no longer exists.
    now = sha256_file(live)
    if now != digest:
        print("\n  the live archive changed while building; run refresh again")
        return 2

    print("\n  staged archive is ready.")
    print("  install it with:  python tools/refresh.py --build --install")
    return 0


def verify() -> int:
    """Prove the staged page actually covers the window before installing it.

    An update renames every bundle in dist/. A test that silently reuses a
    previously extracted copy then exercises *old* JS and reports failures that
    have nothing to do with the new build -- that false alarm cost a debugging
    round. test_occlusion.py restages on its own now; this just runs it.
    """
    script = os.path.join(TOOLS, "test_occlusion.py")
    if not os.path.exists(script):
        print(f"missing {script} (skipping the occlusion check)")
        return 0
    return run([py(), script], "checking that the boot layer covers the window")


def install() -> int:
    if not os.path.exists(STAGED):
        print("no staged archive; run with --build first")
        return 1
    return detach_install()


def detach_install(mode: str = "relaunch", settle: int = 15) -> int:
    """Hand the swap to a scheduled task.

    The swap has to close the app, and this process runs inside that app, so
    doing it inline kills ourselves between "copied the file" and "verified the
    hash" -- exactly the window where a half-install lives. The task is a
    separate root process, so it outlives us.

    `/RL HIGHEST` is deliberately absent: creating a highest-privilege task
    fails with "Access is denied" unless the caller is already elevated, and the
    swap does not need it.
    """
    script = os.path.join(TOOLS, "apply-install.ps1")
    if not os.path.exists(script):
        print(f"missing {script}")
        return 1

    task = "ShorekeeperBootInstall"
    # -NoRelaunch is a switch on apply-install.ps1, so the -Mode value stays valid.
    script_mode = "relaunch" if mode == "no-relaunch" else mode
    extra = " -NoRelaunch" if mode == "no-relaunch" else ""
    args = (
        f'powershell -NoProfile -ExecutionPolicy Bypass -File "{script}" '
        f'-Mode {script_mode} -SettleSeconds {settle}{extra}'
    )

    # Schedule a couple of minutes out, then run it immediately: /sc once
    # insists on a start time, and /run fires it right away regardless.
    when = time.strftime("%H:%M", time.localtime(time.time() + 120))
    for cmd in (
        ["schtasks", "/Delete", "/TN", task, "/F"],
        ["schtasks", "/Create", "/TN", task, "/TR", args, "/SC", "ONCE",
         "/ST", when, "/F"],
        ["schtasks", "/Run", "/TN", task],
    ):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 and cmd[1] != "/Delete":
            print(f"  {cmd[0]} {cmd[1]}: {proc.stderr.strip() or proc.stdout.strip()}")
            return 1

    print()
    print("  swap handed to a detached task (it survives this session ending).")
    print(f"  waits {settle}s -> closes the app -> swaps -> verifies SHA256 -> {mode}.")
    print("  watch:  build\\install-log-<timestamp>.txt")
    print(f"  cancel: schtasks /Delete /TN {task} /F")
    return 0


def restore(live: str) -> int:
    """Put the newest pre-patch archive back, through the same detached swap.

    Restoring is the same operation as installing with a different payload, so
    it goes through the same script. One path means the rollback cannot rot
    while the install path is maintained.
    """
    backup_dir = os.path.join(BUILD, "asar-backup")
    if not os.path.isdir(backup_dir):
        print(f"no backups in {backup_dir}")
        return 1
    # Newest first. install_asar.ps1 writes app.asar.<timestamp>; older by-hand
    # copies use the same shape, so one sort covers both.
    files = sorted(
        (f for f in os.listdir(backup_dir) if f.startswith("app.asar.")),
        reverse=True,
    )
    if not files:
        print("no backup archive found")
        return 1
    latest = os.path.join(backup_dir, files[0])
    size = os.path.getsize(latest)
    print(f"\nrestoring {files[0]}  ({size:,} B)")

    if live and os.path.exists(live) and size == os.path.getsize(live):
        print("  that is the same size as the live archive; nothing to restore")
        return 0

    # Stage it where the installer expects to find its payload.
    os.makedirs(BUILD, exist_ok=True)
    shutil.copyfile(latest, STAGED)
    print(f"  staged -> {STAGED}")
    return detach_install(mode="no-relaunch")


# ------------------------------------------------------------------ main

def main() -> int:
    ap = argparse.ArgumentParser(
        description="Re-attach the boot screen after a DeepSeek Harness update.")
    ap.add_argument("--build", action="store_true",
                    help="re-anchor if the archive is a new build, then rebuild the "
                         "page and repack the archive")
    ap.add_argument("--install", action="store_true",
                    help="swap the staged archive into place (closes the app)")
    ap.add_argument("--verify", action="store_true",
                    help="after building, check that the layer really covers the "
                         "window (runs tools/test_occlusion.py)")
    ap.add_argument("--restore", action="store_true",
                    help="put the newest backup back")
    ap.add_argument("--asar", default=os.environ.get("DSH_APP_ASAR", ""),
                    help="explicit app.asar path (default: resolve the running app)")
    args = ap.parse_args()

    try:
        live = args.asar or _env.live_asar()
    except _env.MissingTool as exc:
        print(exc)
        return 1

    if args.restore:
        return restore(live)

    st = report(live)
    print_state(st)

    # No action flags at all means this is a pure report. Any flag past this
    # point must actually run: `--verify` on its own used to fall into the
    # "covered, nothing to do" branch and exit 0, which reads as "the check
    # passed" when nothing was checked.
    if not (args.build or args.verify or args.install):
        if st["covered"]:
            print("\nnothing to do: the boot screen is already installed.")
            print("to rebuild anyway (e.g. after editing boot.src.html): --build")
        else:
            print("\nrun with --build to rebuild, or --build --install to install.")
        return 0

    if args.build:
        rc = build(live)
        if rc != 0:
            return rc
        st = report(live)

    if args.verify:
        rc = verify()
        if rc != 0:
            print("\n  the occlusion check failed; not installing.")
            return rc

    if args.install:
        return install()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
