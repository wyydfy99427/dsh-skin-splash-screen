# -*- coding: utf-8 -*-
"""Inline every local asset of boot.src.html into a single self-contained boot.html.

Reads  shorekeeper-boot/boot.src.html
Writes shorekeeper-boot/boot.html   (all img/font refs replaced with data: URIs)

Run:  C:\\Python314\\python.exe tools\\build_inline.py
"""
import os
import base64, mimetypes, os, re, sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "boot.src.html")
DST = os.path.join(ROOT, "boot.html")

# url(...) inside CSS or src="..." inside HTML
URL_RE = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)|src\s*=\s*['"]([^'"]+)['"]""")


def is_local(u: str) -> bool:
    if u.startswith(("data:", "http:", "https:", "//", "#")):
        return False
    # expressions like src='...'+c.toDataURL('image/png') are not asset paths
    if any(ch in u for ch in "()+ \t\n") or not u.strip():
        return False
    return True


def to_data_uri(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    mime = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf",
            ".otf": "font/otf", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
            }.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
    with open(path, "rb") as f:
        raw = f.read()
    return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii")), len(raw)


def main():
    with open(SRC, "r", encoding="utf-8") as f:
        html = f.read()

    payload = 0
    cache = {}

    def repl(m):
        nonlocal payload
        u = m.group(1) or m.group(2)
        if not is_local(u):
            return m.group(0)
        p = os.path.normpath(os.path.join(ROOT, u))
        if not os.path.exists(p):
            print("  MISSING", u)
            return m.group(0)
        if p not in cache:
            cache[p] = to_data_uri(p)
        uri, n = cache[p]
        payload += 0  # counted once below
        return m.group(0).replace(u, uri)

    out = URL_RE.sub(repl, html)

    # report what got embedded exactly once per distinct file
    total = 0
    for p, (uri, n) in cache.items():
        total += n
        print("  %-34s %8d B" % (os.path.relpath(p, ROOT), n))

    # any surviving local reference is a build failure, not a warning
    left = [u for u in
            [(m.group(1) or m.group(2)) for m in URL_RE.finditer(out)]
            if is_local(u)]
    print("remaining relative refs:", sorted(set(left)))

    with open(DST, "w", encoding="utf-8") as f:
        f.write(out)
    print("raw payload %.2f MB, output %.2f MB" % (total / 1048576, os.path.getsize(DST) / 1048576))
    print("written", DST)
    if left:
        sys.exit(1)


if __name__ == "__main__":
    main()
