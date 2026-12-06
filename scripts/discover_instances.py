#!/usr/bin/env python3
"""Discover edgetunnel (CF Worker/Pages) VLESS candidates from public sources.

Runs in CI ahead of ``verify_instances.py``.  It only *collects and dedupes*
``vless://`` links whose host is a ``workers.dev`` / ``pages.dev`` domain and
whose transport is WebSocket; opening real Xray sessions is left to the verify
job so discovery stays cheap and rate-limit friendly.

Sources
  * GitHub code search for deployment fingerprints (``ed=2560``, ``cfnew``,
    ``proxyip``, ``edgetunnel`` ...).
  * GitHub repository search for recently updated edgetunnel forks.
  * A curated list of public subscription aggregators.

Outputs ``candidates.json``.  Candidates already present in the inventory or in
``seen-candidates.json`` (recently tested) are excluded, so every daily run
spends its probe budget on genuinely new workers.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

CODE_QUERIES = [
    '"vless://" "workers.dev"',
    '"vless://" "pages.dev"',
    '"vless://" "ed=2560"',
    '"vless://" "proxyip"',
    '"vless://" "cfnew"',
    '"vless://" "edgetunnel"',
    '"workers.dev" "vless" "ws"',
    '"pages.dev" "vless" "ws"',
    '"proxyip" "workers.dev"',
    '"edgetunnel" "订阅"',
]

REPO_QUERIES = [
    "edgetunnel",
    "edgetunnel proxyip",
    "cfnew workers",
    "proxyip vless",
]

SUBSCRIPTION_PATHS = [
    "README.md", "sub.txt", "subscribe.txt", "vless.txt", "nodes.txt",
    "config.txt", "data/sub.txt",
]

AGGREGATORS = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/mfuu/v2ray/master/v2ray",
    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "https://raw.githubusercontent.com/aiboboxx/v2rayfree/main/v2",
    "https://raw.githubusercontent.com/ripaojiedian/freenode/main/sub",
    "https://raw.githubusercontent.com/soroushmirzaei/telegram-configs-collector/main/splitted/mixed",
    "https://raw.githubusercontent.com/Mahdi0024/ProxyCollector/main/proxies.txt",
    "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/server.txt",
    "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.githubusercontent.com/vveg26/get_proxy/main/dist/v2ray.config.txt",
    "https://raw.githubusercontent.com/ts-sf/fly/main/v2",
]

CF_SUFFIX = (".workers.dev", ".pages.dev")
SKIP_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".gz", ".tar",
            ".woff", ".ico", ".pdf", ".mp4")


def candidate_id(c: dict) -> str:
    raw = f"{c['server']}|{int(c['port'])}|{c['uuid']}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def gh(args: list[str], retries: int = 3) -> str:
    for i in range(retries):
        r = subprocess.run(["gh", *args], capture_output=True, text=True,
                           errors="replace")
        if r.returncode == 0:
            return r.stdout
        err = (r.stderr or "").lower()
        if "rate limit" in err or "403" in err or "secondary" in err:
            time.sleep(25 * (i + 1))
            continue
        break
    return ""


def code_search(query: str, pages: int) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for page in range(1, pages + 1):
        out = gh(["api", "-X", "GET", "search/code", "-f", f"q={query}",
                  "-f", "per_page=100", "-f", f"page={page}",
                  "--jq", '.items[]|.repository.full_name+"\t"+.path'])
        got = [tuple(x.split("\t", 1)) for x in out.splitlines() if "\t" in x]
        items += got
        if len(got) < 100:
            break
        time.sleep(7)
    return items


def repo_search(query: str, limit: int) -> list[str]:
    out = gh(["api", "-X", "GET", "search/repositories", "-f", f"q={query}",
              "-f", "sort=updated", "-f", f"per_page={limit}",
              "--jq", '.items[].full_name'])
    return [x for x in out.splitlines() if "/" in x]


def fetch(url: str) -> str:
    r = subprocess.run(["curl", "-fsSL", "--max-time", "30",
                        "--max-filesize", "25000000", url],
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        return ""
    txt = r.stdout
    if "vless://" not in txt:
        try:
            pad = "=" * (-len(txt.strip()) % 4)
            dec = base64.b64decode(txt.strip() + pad).decode("utf-8", "replace")
            if "vless://" in dec:
                txt = dec
        except Exception:  # noqa: BLE001
            pass
    return txt


def parse_links(text: str, source: str) -> list[dict]:
    out = []
    for u in re.findall(r'vless://[^\s"\'<>\\]+', text):
        try:
            p = urllib.parse.urlsplit(u)
        except Exception:  # noqa: BLE001
            continue
        host = (p.hostname or "").lower()
        if not host.endswith(CF_SUFFIX):
            continue
        uuid = (p.username or "").strip()
        if len(uuid) < 30:
            continue
        q = urllib.parse.parse_qs(p.query)
        typ = (q.get("type", ["ws"])[0] or "ws").lower()
        if typ not in ("ws", ""):
            continue
        security = (q.get("security", ["tls"])[0] or "tls").lower()
        if security not in ("tls", "xtls", ""):
            continue
        pathq = q.get("path", ["/"])[0] or "/"
        if q.get("ed") and "ed=" not in pathq:
            pathq += ("&" if "?" in pathq else "?") + "ed=" + q["ed"][0]
        out.append({
            "server": host,
            "port": p.port or 443,
            "uuid": uuid,
            "path": pathq,
            "sni": q.get("sni", [""])[0] or host,
            "host": q.get("host", [""])[0] or host,
            "src": source,
        })
    return out


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="candidates.json")
    ap.add_argument("--instances", default="data/instances.json")
    ap.add_argument("--seen", default="data/seen-candidates.json")
    ap.add_argument("--pages", type=int, default=1)
    ap.add_argument("--repos", type=int, default=30)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seen-ttl-days", type=int, default=14)
    args = ap.parse_args()

    known: set[tuple] = set()
    for c in load_json(Path(args.instances), {}).get("instances", []):
        if c.get("uuid"):
            known.add((c["server"], int(c["port"]), c["uuid"]))
    now = time.time()
    seen_raw = load_json(Path(args.seen), {})
    seen: dict[str, dict] = seen_raw.get("seen", seen_raw)
    skip: set[tuple] = set()
    for entry in seen.values():
        try:
            tested = float(entry.get("last_test", 0))
        except (TypeError, ValueError):
            tested = 0
        if now - tested <= args.seen_ttl_days * 86400:
            skip.add((entry["server"], int(entry["port"]), entry["uuid"]))
    print(f"known inventory: {len(known)}, recently tested: {len(skip)}", flush=True)

    files: list[tuple[str, str]] = []
    for q in CODE_QUERIES:
        got = code_search(q, max(1, args.pages))
        print(f"code {q!r}: {len(got)} files", flush=True)
        files += got
        time.sleep(7)

    repos: list[str] = []
    for q in REPO_QUERIES:
        got = repo_search(q, 50)
        print(f"repos {q!r}: {len(got)}", flush=True)
        repos += got
        time.sleep(3)
    repos = list(dict.fromkeys(repos))
    for repo in repos[: args.repos]:
        for path in SUBSCRIPTION_PATHS:
            files.append((repo, path))
    files = list(dict.fromkeys(files))
    print(f"files to fetch: {len(files)}", flush=True)

    def work(item):
        repo, path = item
        if path.lower().endswith(SKIP_EXT):
            return []
        text = fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/"
                     f"{urllib.parse.quote(path)}")
        return parse_links(text, f"github:{repo}")

    found: dict[tuple, dict] = {}
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for res in ex.map(work, files):
            for c in res:
                key = (c["server"], int(c["port"]), c["uuid"])
                if key not in found:
                    found[key] = c

    for url in AGGREGATORS:
        text = fetch(url)
        for c in parse_links(text, "aggregator:" + url.rsplit("/", 1)[-1]):
            key = (c["server"], int(c["port"]), c["uuid"])
            found.setdefault(key, c)
        print(f"agg {url.rsplit('/', 1)[-1]}: {len(text)}B", flush=True)

    fresh = [c for k, c in found.items() if k not in known and k not in skip]
    fresh.sort(key=lambda c: (c["server"], c["uuid"]))
    for c in fresh:
        c["id"] = candidate_id(c)
    doc = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scanned": len(found),
        "skipped_known": len([k for k in found if k in known]),
        "skipped_seen": len([k for k in found if k in skip and k not in known]),
        "candidates": fresh,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False),
                              encoding="utf-8")
    print(f"new candidates: {len(fresh)} / scanned {len(found)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
