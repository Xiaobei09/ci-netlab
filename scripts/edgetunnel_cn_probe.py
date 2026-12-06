#!/usr/bin/env python3
"""End-to-end probe of a proxy list through real public edgetunnel workers.

Two modes:
  entry   : the pool key is the outbound server address (preferred IP);
            SNI/Host/path/uuid come from the worker.
  proxyip : the worker is the VLESS server and the pool key is carried in
            the path as ``/http://ip:port`` (edgetunnel v1 global outbound);
            this makes the key the actual egress.

The script is deliberately self-contained: Xray is the only external
dependency, and results are written as JSONL incrementally so a CI timeout
still leaves a usable partial artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# name, server, port, uuid, path, sni, host, supports_proxyip
WORKERS = [
    ("yunlw", "yunlw.kicklw.ccwu.cc", 443,
     "1df5dd5b-d028-41a7-84a3-601f284919e1",
     "/read/manhua/bbs/proxyip=104.238.177.144,86.53.110.160,151.242.188.249,83.147.15.17?ed=2560",
     "yunlw.kicklw.ccwu.cc", "yunlw.kicklw.ccwu.cc", True),
    ("free001", "free001.kicklw.ccwu.cc", 443,
     "51a0af77-a60c-4d9b-81a4-f50e1b38d90b",
     "/retrieve/proxyip=146.185.180.44,107.189.22.197,213.188.223.161,194.87.35.130?ed=2560",
     "free001.kicklw.ccwu.cc", "free001.kicklw.ccwu.cc", True),
    ("daqianz", "daqianz.liuwen.ccwu.cc", 443,
     "f664c476-bb9a-4e26-8b62-be1a733b7401",
     "/activity?ed=2560",
     "daqianz.liuwen.ccwu.cc", "daqianz.liuwen.ccwu.cc", True),
    ("farsnewsir", "farsnewsir.pages.dev", 443,
     "5f4e9bd0-4c9a-416b-92c3-ca43174728de",
     "/?ed=2560", "farsnewsir.pages.dev", "farsnewsir.pages.dev", True),
    ("yongge", "yongge-6io.pages.dev", 443,
     "0861dce3-527f-471e-937d-444cbffe6586",
     "/?ed=2560", "yongge-6io.pages.dev", "yongge-6io.pages.dev", False),
    ("jamph", "jamph131-1228.pages.dev", 443,
     "9419f782-b18e-4c4b-ae95-a7a279fd021f",
     "/Telegram-WangCai2", "jamph131-1228.pages.dev", "jamph131-1228.pages.dev", False),
    ("c7zq8", "c7zq8neuuycs.shahincrow05.workers.dev", 443,
     "50414e45-4c5f-5a45-5553-cb1b1e55af4e",
     "/stream/PANEL_ZEUS/cb1b1e55af4e", "c7zq8neuuycs.shahincrow05.workers.dev",
     "c7zq8neuuycs.shahincrow05.workers.dev", False),
    ("fetu", "fetu-h75c.biso-8npjxp.workers.dev", 443,
     "d72527e1-0091-46ad-ba0b-e2197613ffed",
     "/stream/DEVCOP/e2197613ffed?ed=2048", "fetu-h75c.biso-8npjxp.workers.dev",
     "fetu-h75c.biso-8npjxp.workers.dev", False),
    ("rtre", "f4mld9lth15fjp.rtre7431.workers.dev", 443,
     "59d075d5-01df-4f04-ba07-b4a5af9fe8ba",
     "/vl-9knwuu5e?ed=2560", "f4mld9lth15fjp.rtre7431.workers.dev",
     "f4mld9lth15fjp.rtre7431.workers.dev", False),
    ("spsudu", "spsudu.pages.dev", 443,
     "57715fc4-f787-4e90-9eb2-53fa515fbf37",
     "/", "spsudu.pages.dev", "spsudu.pages.dev", False),
]
WORKER_MAP = {w[0]: w for w in WORKERS}

#: edgetunnel v1 deployments whose path also accepts the ``/http://host:port``
#: global-outbound form.  Everything else is a cfnew/panel deployment.
V1_NAMES = {"yunlw", "free001", "daqianz", "farsnewsir"}


def load_instances(path: str) -> None:
    """Replace the hardcoded worker table with a validated inventory.

    ``data/instances.json`` is written by the subscription-verify pipeline, so
    the next send-to-China run reuses the nodes proven to carry traffic
    instead of rediscovering them.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = []
    for c in data.get("instances", []):
        if c.get("status", "active") != "active" or not c.get("uuid"):
            continue
        rows.append((
            c["name"], c["server"], int(c["port"]), c["uuid"], c["path"],
            c["sni"], c["host"], c["name"] in V1_NAMES,
        ))
    if not rows:
        raise SystemExit(f"no active instances in {path}")
    WORKERS[:] = rows
    WORKER_MAP.clear()
    WORKER_MAP.update({w[0]: w for w in rows})
    print(f"instances loaded: {len(rows)}")


_lock = threading.Lock()


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_port(port: int, timeout: float = 3.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def curl(port: int, url: str, timeout: float = 12.0, follow: bool = False):
    cmd = ["curl", "--noproxy", "", "-x", f"socks5h://127.0.0.1:{port}",
           "-sS", "--compressed", "--max-time", str(timeout), "-A", UA]
    if follow:
        cmd.append("-L")
    cmd += ["-o", "/dev/null", "-w", "%{http_code} %{url_effective}"]
    try:
        r = subprocess.run(cmd + [url], capture_output=True, text=True,
                           timeout=timeout + 4)
        out = (r.stdout or r.stderr).strip()
        return out[:300]
    except Exception as exc:  # noqa: BLE001
        return f"ERR {str(exc)[:120]}"


def curl_code(port: int, url: str, timeout: float = 12.0, follow: bool = False):
    cmd = ["curl", "--noproxy", "", "-x", f"socks5h://127.0.0.1:{port}",
           "-sS", "--compressed", "--max-time", str(timeout), "-A", UA]
    if follow:
        cmd.append("-L")
    cmd += ["-o", "/dev/null", "-w", "%{http_code} %{redirect_url}"]
    try:
        r = subprocess.run(cmd + [url], capture_output=True, text=True,
                           timeout=timeout + 4)
        return (r.stdout or r.stderr).strip()[:300]
    except Exception as exc:  # noqa: BLE001
        return f"ERR {str(exc)[:120]}"


def trace(port: int):
    cmd = ["curl", "--noproxy", "", "-x", f"socks5h://127.0.0.1:{port}",
           "-sS", "--max-time", "8", "-A", UA,
           "https://www.cloudflare.com/cdn-cgi/trace"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        body = r.stdout or ""
        data = {}
        for line in body.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k in ("ip", "loc", "colo"):
                    data[k] = v.strip()
        return data
    except Exception:  # noqa: BLE001
        return {}


def build_config(worker, mode: str, key: str, port: int):
    name, server, wport, uuid, path, sni, host, _ = worker
    if mode == "proxyip":
        # v1 global outbound: worker is the server, key is the exit.
        address = server
        out_port = wport
        out_path = f"/http://{key}"
        out_sni = sni
        out_host = host
    else:
        ip, _, kport = key.partition(":")
        address = ip
        out_port = int(kport or 443)
        out_path = path
        out_sni = sni
        out_host = host
    return {
        "log": {"loglevel": "warning"},
        "inbounds": [{"listen": "127.0.0.1", "port": port, "protocol": "socks",
                      "settings": {"udp": False}}],
        "outbounds": [{
            "protocol": "vless",
            "settings": {"vnext": [{
                "address": address, "port": out_port,
                "users": [{"id": uuid, "encryption": "none"}],
            }]},
            "streamSettings": {
                "network": "ws", "security": "tls",
                "tlsSettings": {"serverName": out_sni, "allowInsecure": True,
                                "alpn": ["http/1.1"]},
                "wsSettings": {"path": out_path, "headers": {"Host": out_host}},
            },
        }],
    }


def probe_one(xray: str, key: str, mode: str, worker_name: str, do_trace: bool):
    worker = WORKER_MAP[worker_name]
    port = free_port()
    cfg = build_config(worker, mode, key, port)
    fd, path = tempfile.mkstemp(suffix=".json", prefix="xray-")
    os.write(fd, json.dumps(cfg).encode())
    os.close(fd)
    proc = subprocess.Popen([xray, "run", "-c", path],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rec = {"key": key, "worker": worker_name, "mode": mode}
    try:
        if not wait_port(port, 2.5):
            rec["error"] = "socks_not_ready"
            return rec
        # One probe decides whether the tunnel is up at all.  Bailing out on a
        # dead key here is what keeps the full 45k run inside the CI budget:
        # a dead entry otherwise costs 4 back-to-back timeouts (~45s).
        g = curl_code(port, "https://www.google.com/", 8)
        rec["google"] = g
        g_code = g.split(" ", 1)[0]
        g_loc = g.split(" ", 1)[1] if " " in g else ""
        rec["google_code"] = g_code
        rec["google_loc"] = g_loc
        rec["hk"] = ".com.hk" in g_loc.lower() or ".google.com.hk" in g_loc.lower()
        if not g_code.isdigit() or g_code in ("000", "0000"):
            rec["ok"] = False
            return rec
        # 0-byte endpoints: the youtube.com landing page alone is 1 MB, and the
        # full 45k sweep must not burn tens of GB of a volunteer worker's quota.
        yt = curl_code(port, "https://www.youtube.com/generate_204", 6)
        rec["youtube"] = yt
        rec["yt_code"] = yt.split(" ", 1)[0]
        srch = curl_code(port, "https://www.google.com/search?q=weather&gl=US", 8, follow=True)
        rec["search"] = srch
        rec["sorry"] = "/sorry" in srch.lower()
        rec["blocked"] = srch.split(" ", 1)[0] == "429"
        rec["ok"] = g_code.isdigit() and g_code not in ("000", "0000") or \
                    (yt.split(" ", 1)[0].isdigit() and not yt.startswith("000"))
        if do_trace and rec["ok"]:
            rec.update(trace(port))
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


def probe_one_safe(xray: str, key: str, mode: str, worker_name: str,
                   do_trace: bool) -> dict:
    """Always return a row, even when Xray/setup fails for one key.

    The full-pool coverage gate counts one row per key; an uncaught exception
    in a worker thread would otherwise abort the shard and silently shrink
    coverage.
    """
    try:
        return probe_one(xray, key, mode, worker_name, do_trace)
    except Exception as exc:  # noqa: BLE001
        return {
            "key": key,
            "worker": worker_name,
            "mode": mode,
            "error": f"{type(exc).__name__}: {exc}",
        }


def shard_of(key: str, index: int, count: int) -> bool:
    h = int(hashlib.sha1(key.encode()).hexdigest(), 16)
    return h % count == index


def parse_keys(path: Path):
    keys = []
    seen = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key = line.split("#", 1)[0].strip()
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    return keys


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--xray", default="/tmp/xray/xray")
    ap.add_argument("--mode", choices=["entry", "proxyip"], default="entry")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--only-workers", default="")
    ap.add_argument("--instances", default="")
    args = ap.parse_args()

    idx, cnt = (int(x) for x in args.shard.split("/", 1))
    keys = parse_keys(args.source)
    if args.limit:
        keys = keys[:args.limit]
    keys = [k for k in keys if shard_of(k, idx, cnt)]
    if args.instances:
        load_instances(args.instances)
    only = {x.strip() for x in args.only_workers.split(",") if x.strip()}
    workers = [w for w in WORKERS if not only or w[0] in only]
    if args.mode == "proxyip":
        workers = [w for w in workers if w[7]]
    if not workers:
        print("no workers for mode", args.mode, file=sys.stderr)
        return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    total = len(keys)
    done = 0
    t0 = time.time()
    with args.out.open("w", encoding="utf-8") as fh, \
            ThreadPoolExecutor(max_workers=max(1, args.threads)) as ex:
        futs = {}
        for i, key in enumerate(keys):
            worker = workers[i % len(workers)]
            futs[ex.submit(
                probe_one_safe, args.xray, key, args.mode, worker[0],
                args.trace)] = key
        for fut in as_completed(futs):
            rec = fut.result()
            done += 1
            with _lock:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
            if done % 20 == 0 or done == total:
                el = time.time() - t0
                print(f"{done}/{total} {el:.0f}s {done/max(el,1):.2f}/s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
