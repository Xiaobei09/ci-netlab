#!/usr/bin/env python3
"""Validate every node of a downloaded subscription with a real Xray client.

This is the "receive + verify" half of the subscription pipeline.  The file it
checks is the artifact the previous job uploaded, so a broken encoder, a lost
path parameter or a dead worker is caught before the list is reused by the
next send-to-China (Google region) run.

Output:
  * ``validated-instances.json`` — same schema as ``data/instances.json``,
    containing only nodes that actually carried a Google request.
  * ``subscription-report.md``   — per-node result table.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edgetunnel_cn_probe as P  # noqa: E402


def decode_sub(raw: str) -> str:
    text = raw.strip()
    if "vless://" in text:
        return text
    try:
        pad = "=" * (-len(text) % 4)
        return base64.b64decode(text + pad, validate=False).decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return text


def parse_sub(text: str) -> list[dict]:
    out, seen = [], set()
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("vless://"):
            continue
        p = urlsplit(line)
        q = parse_qs(p.query)
        name = unquote(p.fragment) or (p.hostname or "?")
        c = {
            "name": name,
            "server": (p.hostname or "").lower(),
            "port": p.port or 443,
            "uuid": p.username or "",
            "path": q.get("path", ["/"])[0],
            "sni": q.get("sni", [""])[0] or (p.hostname or ""),
            "host": q.get("host", [""])[0] or (p.hostname or ""),
            "src": "subscription",
        }
        ident = (c["server"], c["port"], c["uuid"])
        if not c["server"] or not c["uuid"] or ident in seen:
            continue
        seen.add(ident)
        out.append(c)
    return out


def probe(xray: str, c: dict) -> dict:
    worker = (c["name"], c["server"], c["port"], c["uuid"], c["path"],
              c["sni"], c["host"], False)
    port = P.free_port()
    cfg = P.build_config(worker, "entry", f"{c['server']}:{c['port']}", port)
    fd, path = tempfile.mkstemp(suffix=".json", prefix="sub-verify-")
    os.write(fd, json.dumps(cfg).encode())
    os.close(fd)
    proc = subprocess.Popen([xray, "run", "-c", path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rec = dict(c)
    try:
        if not P.wait_port(port, 3):
            rec.update(ok=False, error="socks_not_ready")
            return rec
        g = P.curl_code(port, "https://www.google.com/", 8)
        code = g.split(" ", 1)[0]
        rec["google"] = g[:160]
        rec["ok"] = code.isdigit() and code not in ("000", "0000")
        if rec["ok"]:
            rec["youtube"] = P.curl_code(
                port, "https://www.youtube.com/generate_204", 6
            ).split(" ", 1)[0]
            rec["trace"] = P.trace(port)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            proc.kill()
        try:
            os.unlink(path)
        except OSError:
            pass
    return rec


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sub", required=True)
    ap.add_argument("--xray", default="/tmp/xray/xray")
    ap.add_argument("--out", default="dist/validated-instances.json")
    ap.add_argument("--report", default="dist/subscription-report.md")
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--inventory", default="",
                    help="full instances.json to update with per-node status")
    ap.add_argument("--inventory-out", default="dist/instances.json")
    args = ap.parse_args()

    text = decode_sub(Path(args.sub).read_text(encoding="utf-8", errors="replace"))
    nodes = parse_sub(text)
    if not nodes:
        print("no vless nodes in subscription", file=sys.stderr)
        return 2
    print(f"nodes in subscription: {len(nodes)}")

    with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
        results = list(ex.map(lambda c: probe(args.xray, c), nodes))

    valid = [r for r in results if r.get("ok")]
    import datetime as _dt
    ts = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {
        "updated_at": ts,
        "source": "subscription-verify",
        "instances": [
            {k: r.get(k) for k in ("name", "server", "port", "uuid", "path",
                                   "sni", "host", "src")}
            | {"status": "active", "last_ok": ts}
            for r in valid
        ],
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.inventory:
        inv_doc = json.loads(Path(args.inventory).read_text(encoding="utf-8"))
        inv = {(c["server"], int(c["port"]), c["uuid"]): c
               for c in inv_doc.get("instances", []) if c.get("uuid")}
        for r in results:
            k = (r["server"], int(r["port"]), r["uuid"])
            c = inv.get(k, {})
            for f in ("name", "server", "port", "uuid", "path", "sni", "host", "src"):
                if r.get(f) is not None and not (f == "name" and c.get("name")):
                    c[f] = r.get(f)
            c["status"] = "active" if r.get("ok") else "dead"
            c["last_test"] = ts
            if r.get("ok"):
                c["last_ok"] = ts
            c["verified_via"] = "subscription"
            inv[k] = c
        inv_doc["instances"] = list(inv.values())
        inv_doc["updated_at"] = ts
        Path(args.inventory_out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.inventory_out).write_text(
            json.dumps(inv_doc, indent=2, ensure_ascii=False), encoding="utf-8")
        active = sum(1 for c in inv.values() if c.get("status") == "active")
        print(f"inventory updated: active {active} / {len(inv)}")

    lines = [
        "# Subscription verify",
        "",
        f"- nodes: **{len(results)}**",
        f"- valid: **{len(valid)}** ({len(valid)/len(results)*100:.1f}%)",
        "",
        "| node | server | google | youtube | loc |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        tr = r.get("trace") or {}
        lines.append(
            f"| {r['name']} | {r['server']}:{r['port']} | "
            f"{str(r.get('google', '')).split(' ', 1)[0]} | "
            f"{r.get('youtube', '')} | {tr.get('loc', '')} |"
        )
    lines.append("")
    Path(args.report).write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
