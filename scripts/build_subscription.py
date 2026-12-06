#!/usr/bin/env python3
"""Build a standard VLESS subscription from ``data/instances.json``.

The subscription is plain base64 VLESS links, i.e. what a client (v2rayN,
mihomo, sing-box) expects from a ``sub`` URL.  Building it is the "send" half
of the subscription pipeline: the workflow uploads it as an artifact, then a
second job downloads it back and validates every node it contains.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import quote, urlencode


def vless_url(c: dict) -> str:
    query = urlencode(
        {
            "encryption": "none",
            "security": "tls",
            "sni": c["sni"],
            "type": "ws",
            "host": c["host"],
            "path": c["path"],
        },
        quote_via=quote,
        safe="",
    )
    return (
        f"vless://{c['uuid']}@{c['server']}:{c['port']}?{query}"
        f"#{quote(c['name'], safe='')}"
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--instances", default="data/instances.json")
    ap.add_argument("--out-dir", default="dist")
    args = ap.parse_args()

    data = json.loads(Path(args.instances).read_text(encoding="utf-8"))
    active = [
        c for c in data.get("instances", [])
        if c.get("status", "active") == "active" and c.get("uuid") and c.get("server")
    ]
    if not active:
        print("no active instances", file=sys.stderr)
        return 2

    lines = [vless_url(c) for c in active]
    plain = "\n".join(lines) + "\n"
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "sub-plain.txt").write_text(plain, encoding="utf-8")
    (out / "sub-base64.txt").write_text(
        base64.b64encode(plain.encode()).decode(), encoding="utf-8"
    )
    digest = hashlib.sha256(plain.encode()).hexdigest()[:16]
    print(f"instances: {len(active)}")
    print(f"sha256: {digest}")
    for c in active:
        print(f"  {c['name']:14} {c['server']}:{c['port']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
