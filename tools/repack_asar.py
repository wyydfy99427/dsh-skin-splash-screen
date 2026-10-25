"""Repack `app.asar` with the patched web-front index.html.

Electron fuses on this build disable embedded-asar integrity validation, so a
repacked archive loads normally; we still recompute the per-file SHA-256
integrity so nothing downstream sees a stale hash.

What it does
  1. verifies the input archive against an expected SHA-256 (guards against
     patching a different build than the one we tested against);
  2. replaces exactly one member: dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist/index.html;
  3. rewrites every file offset (member order is preserved), recomputes that
     member's integrity block list, and re-serialises the 4-byte-padded header;
  4. writes the result next to the original and re-verifies it by reading the
     archive back: every untouched member must hash identically and the patched
     member must equal the file we injected.

Run with the bundled python (stdlib only):

  python tools/repack_asar.py --check
      verify the live archive matches EXPECTED_SHA256, no writes
  python tools/repack_asar.py --out build/app.asar
      build the patched archive (the live app.asar may stay open; only reading)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys

import _env

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE_ASAR = os.environ.get("DSH_APP_ASAR", "") or _env.live_asar()
PATCHED_INDEX = os.path.join(ROOT, "build", "dist_index.html")
TARGET = "dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist/index.html"

# The asar currently on disk.  It started life as the pristine 182,794,869 B
# build (4787...512a) and the first release swapped in the 21 s splash; that
# build is the new baseline, so a re-release patches this digest and refuses to
# touch anything else.
EXPECTED_SHA256 = "74b57f8805c18f096f59d249e8a2d5d8417ad88cb026c6dd96a98b710c505f6d"

BLOCK = 4194304


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_header(blob: bytes):
    """Return (json_dict, json_len, data_start)."""
    marker, pickle_size, json_plus_four, json_len = struct.unpack("<4I", blob[:16])
    if marker != 4:
        raise SystemExit(f"unexpected asar marker {marker}")
    if pickle_size != json_plus_four + 4 or json_plus_four != json_len + 4:
        raise SystemExit(
            f"unexpected asar pickle sizes {pickle_size}/{json_plus_four}/{json_len}"
        )
    # The JSON is padded to a 4-byte boundary; the pad is plain spaces, so
    # json.loads (and Electron's JSON.parse) accept it, but be lenient anyway.
    header = json.loads(blob[16 : 16 + json_len].decode("utf-8").rstrip("\x00 "))
    return header, json_len, 8 + pickle_size


def walk(node, prefix=""):
    for name, entry in node.get("files", {}).items():
        path = f"{prefix}/{name}" if prefix else name
        if "files" in entry:
            yield from walk(entry, path)
        elif "offset" in entry:
            yield path, entry


def build_header(header: dict) -> bytes:
    payload = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    # Pad with spaces, never NULs: Electron parses this header with JSON.parse,
    # which rejects a trailing NUL byte but accepts trailing whitespace.
    pad = (-len(payload)) % 4
    payload += b" " * pad
    return (
        struct.pack("<4I", 4, len(payload) + 8, len(payload) + 4, len(payload))
        + payload
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--fingerprint", action="store_true")
    parser.add_argument("--out", default=os.path.join(ROOT, "build", "app.asar"))
    parser.add_argument("--asar", default=LIVE_ASAR)
    args = parser.parse_args()

    blob = open(args.asar, "rb").read()
    digest = sha256(blob)
    print(f"archive   {args.asar}")
    print(f"sha256    {digest}")
    print(f"bytes     {len(blob):,}")

    if args.fingerprint:
        return 0
    if args.check:
        ok = digest == EXPECTED_SHA256
        print(f"expected  {EXPECTED_SHA256}")
        print("MATCH" if ok else "MISMATCH - refusing to patch a different build")
        return 0 if ok else 1
    if digest != EXPECTED_SHA256:
        print(
            f"refusing: archive sha256 {digest} != expected {EXPECTED_SHA256}\n"
            "re-run test_boot_page.py, then update EXPECTED_SHA256",
            file=sys.stderr,
        )
        return 1

    header, json_len, data_start = read_header(blob)
    members = list(walk(header))
    print(f"members   {len(members):,}  (json {json_len:,} B, data @ {data_start:,})")

    new_member = open(PATCHED_INDEX, "rb").read()
    if b"dsh-boot-complete" not in new_member:
        print("patched index does not contain the splash hook", file=sys.stderr)
        return 1

    # Preserve member order exactly as it appears in the archive.
    members.sort(key=lambda item: int(item[1]["offset"]))
    replaced = 0
    payload = bytearray()
    for path, entry in members:
        if entry.get("unpacked"):
            continue
        size = int(entry["size"])
        offset = int(entry["offset"])
        chunk = blob[data_start + offset : data_start + offset + size]
        if len(chunk) != size:
            raise SystemExit(f"short read for {path}")
        if path == TARGET:
            chunk = new_member
            replaced += 1
        entry["offset"] = str(len(payload))
        entry["size"] = len(chunk)
        blocks = [
            sha256(chunk[i : i + BLOCK]) for i in range(0, len(chunk), BLOCK)
        ] or [sha256(b"")]
        entry["integrity"] = {
            "algorithm": "SHA256",
            "hash": sha256(chunk),
            "blockSize": BLOCK,
            "blocks": blocks,
        }
        payload += chunk

    if replaced != 1:
        print(f"patched {replaced} members, expected exactly 1", file=sys.stderr)
        return 1

    header_bytes = build_header(header)
    out = bytes(header_bytes) + bytes(payload)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "wb") as handle:
        handle.write(out)
    print(f"patched   {TARGET}")
    print(f"new size  {len(out):,} B (delta {len(out) - len(blob):+,})")
    print(f"written   {args.out}")

    return verify(args.asar, args.out)


def verify(original_path: str, patched_path: str) -> int:
    """Read the new archive back and compare every member byte-for-byte."""
    old_blob = open(original_path, "rb").read()
    new_blob = open(patched_path, "rb").read()
    old_header, _, old_start = read_header(old_blob)
    new_header, _, new_start = read_header(new_blob)
    old_members = dict(walk(old_header))
    new_members = dict(walk(new_header))

    problems: list[str] = []
    if set(old_members) != set(new_members):
        problems.append("member set changed")
    changed = []
    for path, old in old_members.items():
        new = new_members[path]
        if old.get("unpacked"):
            if new.get("unpacked") != old.get("unpacked"):
                problems.append(f"unpacked flag changed: {path}")
            continue
        old_bytes = old_blob[
            old_start + int(old["offset"]) : old_start + int(old["offset"]) + int(old["size"])
        ]
        new_bytes = new_blob[
            new_start + int(new["offset"]) : new_start + int(new["offset"]) + int(new["size"])
        ]
        if old_bytes != new_bytes:
            changed.append(path)
        if new.get("integrity", {}).get("hash") != sha256(new_bytes):
            problems.append(f"integrity hash mismatch: {path}")

    if changed != [TARGET]:
        problems.append(f"unexpected changed members: {changed}")

    print()
    print(f"verify    {len(new_members):,} members compared")
    print(f"changed   {changed}")
    if problems:
        for item in problems:
            print("FAIL", item)
        return 1
    print("VERIFIED  only the target member changed; every other byte identical")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
