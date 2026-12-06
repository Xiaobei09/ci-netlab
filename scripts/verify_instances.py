#!/usr/bin/env python3
"""Verify discovered edgetunnel candidates with real Xray VLESS sessions.

Runs as a matrix job: each shard takes a stable slice of ``candidates.json`` and
opens one tunnel per (candidate, pool key) pair.  A worker is marked alive only
if a Google request returns a digit HTTP code other than 000/0000; YouTube
``generate_204`` and an egress trace are recorded as evidence.

Failures are retried with a second pool key because a dead entry edge says
nothing about the worker itself.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import edgetunnel_cn_probe as P  # noqa: E402

DEFAULT_POOL = ("https://raw.githubusercontent.com/Xiaobei09/proxyip/"
                "c00b4b04a8601f01f27422e5b1a85efeea2c3901/"
                "data/valid/all_cn.txt")


def short_name(server: str, uuid: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9-]+", "-", server.split(".")[0]).strip("-")
    return f"{(base or 'cf')[:18]}-{uuid[:4]}"


#: A dead row still has to carry the Worker identity (host/sni/path), otherwise
#: the next discovery run cannot match a front-IP variant against ``seen``.
DEAD_FIELDS = ("id", "server", "port", "uuid", "name", "path", "sni", "host",
               "src")


def dead_record(c: dict) -> dict:
    return {k: c.get(k) for k in DEAD_FIELDS}


def load_keys(path: str, count: int, salt: int = 0) -> list[str]:
    keys, seen = [], set()
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        k = line.split("#", 1)[0].strip()
        if k and k not in seen:
            seen.add(k)
            keys.append(k)
    if not keys:
        raise SystemExit(f"no keys in {path}")
    # R2283: the first run gave every shard the same two entry keys, so one bad
    # edge pair could fail every candidate in the run.  Salt by shard and
    # sample without replacement; a live worker still needs only one good key.
    rng = random.Random(20261206 + salt)
    return rng.sample(keys, min(max(1, count), len(keys)))


def probe(c: dict, key: str) -> dict:
    worker = (c["name"], c["server"], int(c["port"]), c["uuid"], c["path"],
              c["sni"], c["host"], False)
    port = P.free_port()
    cfg = P.build_config(worker, "entry", key, port)
    fd, path = tempfile.mkstemp(suffix=".json", prefix="verify-")
    os.write(fd, json.dumps(cfg).encode())
    os.close(fd)
    proc = subprocess.Popen([args.xray, "run", "-c", path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rec = {"key": key}
    try:
        if not P.wait_port(port, 3):
            rec["g"] = "socks"
            return rec
        g = P.curl_code(port, "https://www.google.com/", 8)
        rec["g"] = g.split(" ", 1)[0]
        if rec["g"].isdigit() and rec["g"] not in ("000", "0000"):
            rec["yt"] = P.curl_code(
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


def stable_shard(c: dict, shards: int) -> int:
    h = int(hashlib.sha1(c["id"].encode()).hexdigest(), 16)
    return h % shards


def main() -> int:
    global args
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default="candidates.json")
    ap.add_argument("--pool", default="/tmp/all_cn.txt")
    ap.add_argument("--xray", default="/tmp/xray/xray")
    ap.add_argument("--out", default="dist/verified.json")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--keys", type=int, default=3)
    args = ap.parse_args()

    idx, cnt = (int(x) for x in args.shard.split("/", 1))
    doc = json.loads(Path(args.candidates).read_text(encoding="utf-8"))
    cands = [c for c in doc.get("candidates", [])
             if stable_shard(c, cnt) == idx]
    keys = load_keys(args.pool, args.keys, idx)
    used = set()
    for c in cands:
        name = short_name(c["server"], c["uuid"])
        while name in used:
            name += "x"
        used.add(name)
        c["name"] = name
    print(f"shard {idx}/{cnt}: {len(cands)} candidates, keys={keys}", flush=True)

    ok, dead = [], []
    with ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
        futures = {ex.submit(_try, c, keys): c for c in cands}
        for fut in futures:
            c, rec, err = fut.result()
            if rec:
                inst = {k: c.get(k) for k in
                        ("name", "server", "port", "uuid", "path", "sni",
                         "host", "src")}
                inst.update(status="active", google=rec["g"],
                            youtube=rec.get("yt", ""),
                            trace=rec.get("trace", {}))
                ok.append(inst)
                print(f"OK  {c['name']:22} {c['server']}:{c['port']} "
                      f"g={rec['g']} loc={rec.get('trace', {}).get('loc', '')}",
                      flush=True)
            else:
                row = dead_record(c)
                if err:
                    row["error"] = err
                dead.append(row)
                print(f"--  {c['name']:22} {c['server']}:{c['port']}"
                      f"{'  ' + err if err else ''}", flush=True)

    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "shard": args.shard,
        "tested": len(cands),
        "ok": ok,
        "dead": dead,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False),
                              encoding="utf-8")
    print(f"valid {len(ok)} / {len(cands)}")
    return 0


def _try(c: dict, keys: list[str]) -> tuple[dict, dict | None, str]:
    last_error = ""
    for key in keys:
        try:
            rec = probe(c, key)
        except Exception as e:  # noqa: BLE001
            # One bad candidate/config must not abort a whole shard.
            last_error = f"{type(e).__name__}: {e}"
            continue
        g = str(rec.get("g", ""))
        if g.isdigit() and g not in ("000", "0000"):
            rec["g"] = g
            return c, rec, ""
    return c, None, last_error


if __name__ == "__main__":
    sys.exit(main())
