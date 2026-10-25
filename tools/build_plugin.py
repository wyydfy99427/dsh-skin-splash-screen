"""Build the plugin's client.js by embedding the splash document.

Input : <root>/boot.html              (fully inlined, 10 assets as data: URIs)
        plugin/<name>/src/client.tpl.js
Output: plugin/<name>/client.js

The splash document is gzip-compressed and base64-encoded so the bundle carries
valid UTF-8 ASCII only. base64(gzip(x)) is ~25% smaller than base64(x) here
because boot.html is dominated by base64 data: URIs that gzip cannot shrink but
base64 inflates by 4/3 either way.

Run with the bundled python (no third-party imports required).
"""

from __future__ import annotations

import base64
import gzip
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = os.path.join(ROOT, "plugin", "dsh-shorekeeper-boot")
SPLASH = os.path.join(ROOT, "boot.html")
TEMPLATE = os.path.join(PLUGIN, "src", "client.tpl.js")
OUTPUT = os.path.join(PLUGIN, "client.js")

MARKER = "__SPLASH_B64__"


def main() -> int:
    html = open(SPLASH, "rb").read()
    packed = gzip.compress(html, 9)
    payload = base64.b64encode(packed).decode("ascii")

    template = open(TEMPLATE, "r", encoding="utf-8").read()
    if template.count(MARKER) != 1:
        print(f"template must contain exactly one {MARKER}", file=sys.stderr)
        return 1

    built = template.replace(MARKER, payload)
    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(built)

    print(f"html      {len(html):>10,} B")
    print(f"gzip      {len(packed):>10,} B")
    print(f"base64    {len(payload):>10,} B")
    print(f"client.js {len(built.encode('utf-8')):>10,} B -> {OUTPUT}")

    # Sanity: the produced module must be pure ASCII so no loader can mangle it.
    try:
        built.encode("ascii")
    except UnicodeEncodeError as error:
        print(f"non-ASCII byte in output: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
