#!/usr/bin/env python3
"""Discover edgetunnel (CF Worker/Pages) VLESS candidates from public sources.

Runs in CI ahead of ``verify_instances.py``.  It only *collects and dedupes*
``vless://`` links whose host is a ``workers.dev`` / ``pages.dev`` domain and
whose transport is WebSocket; opening real Xray sessions is left to the verify
job so discovery stays cheap and rate-limit friendly.

Scope (R2283 audit)
  * GitHub code search is the only source that produced fresh Worker links;
    the first run saw 222 candidates from 493 files.  Paginating the productive
    queries to 3 pages found another 91 candidates from 1328 files, so search
    depth is not the main bottleneck.
  * Repository trees are enumerated instead of probing seven hard-coded paths:
    most subscriptions live in ``subs/vless_*.txt`` or ``output/*``.  A 91-repo
    tree census produced 196 additional candidates (176 distinct workers).
  * Public aggregators are kept as a cheap breadth check; six of the original
    twelve URLs were dead (0 bytes) and most survivors carry IP entries.
  * Custom-domain frontends are accepted when the link's ``sni``/``host`` is a
    CF Worker/Pages name, because three active production workers use custom
    domains that the old suffix-only filter could not see.

Outputs ``candidates.json``.  Candidates already present in the inventory or in
``seen-candidates.json`` (recently tested) are excluded, so every daily run
spends its probe budget on genuinely new workers.  Identity is the VLESS
request actually dialled: ``(host/sni endpoint, uuid, path)``.  Public
subscriptions list the same Worker behind many front IPs and edge ports; those
collapse to one probe, and a direct ``*.workers.dev`` name is preferred over a
random front IP.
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
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

# R2283: the first round showed that GitHub code search is the only source that
# produces fresh Worker links; the quoted ``vless://`` forms returned 0 files in
# CI (GitHub tokenizes the scheme away), while the plain-term forms returned
# hundreds.  Keep only the productive forms and paginate them.
CODE_QUERIES = [
    '"workers.dev" "vless" "ws"',
    '"pages.dev" "vless" "ws"',
    '"proxyip" "workers.dev"',
    '"cfnew"',
    'vless workers.dev',
    'vless pages.dev',
    '"edgetunnel"',
    '"ed=2560"',
]

REPO_QUERIES = [
    "edgetunnel",
    "edgetunnel proxyip",
    "cfnew workers",
    "proxyip vless",
]

#: Fallback when a repository tree cannot be listed.  The tree path is the
#: primary source: most repos publish ``subs/vless_*.txt`` (kort0881) or
#: ``output/*`` files that are not in this fixed list.
SUBSCRIPTION_PATHS = [
    "README.md", "sub.txt", "subscribe.txt", "vless.txt", "nodes.txt",
    "config.txt", "data/sub.txt",
]

#: Public aggregators.  R2283 audit: six of the old twelve URLs return 0 bytes
#: (deleted/renamed repos); the survivors mostly carry IP entries, not Worker
#: domains, so they are kept only as a cheap breadth check.
AGGREGATORS = [
    "https://raw.githubusercontent.com/barry-far/V2ray-Config/main/All_Configs_Sub.txt",
    "https://raw.githubusercontent.com/Pawdroid/Free-servers/main/sub",
    "https://raw.githubusercontent.com/ripaojiedian/freenode/main/sub",
    "https://raw.githubusercontent.com/ALIILAPRO/v2rayNG-Config/main/server.txt",
    "https://raw.githubusercontent.com/ermaozi/get_subscribe/main/subscribe/v2ray.txt",
    "https://raw.githubusercontent.com/ts-sf/fly/main/v2",
]

CF_SUFFIX = (".workers.dev", ".pages.dev")
SKIP_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".gz", ".tar",
            ".woff", ".ico", ".pdf", ".mp4")
TEXT_EXT = (".txt", ".yaml", ".yml", ".json", ".md", "")
#: Cloudflare edge ports.  A Worker answers on all of them, so one candidate
#: per ``(server, uuid)`` is enough; 443 is the least surprising first try.
PORT_PREF = (443, 8443, 2053, 2083, 2087, 2096)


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


def path_score(path: str) -> int:
    """Rank repository files by how likely they are an edgetunnel subscription."""
    lp = path.lower()
    base = lp.rsplit("/", 1)[-1]
    score = 0
    if "vless" in lp:
        score += 100
    if "sub" in lp:
        score += 40
    for key in ("node", "proxy", "config", "clash", "base64", "mixed",
                "all", "free", "feed", "output"):
        if key in lp:
            score += 15
    if "/" not in path:
        score += 10
    if base.endswith((".yml", ".yaml")):
        score -= 5
    return score


def repo_tree_files(repo: str, cap: int) -> list[tuple[str, str]]:
    """List a repo tree and return the best candidate subscription files.

    ``cap`` is per repo.  A tree call is one API request, while a raw fetch is
    free, so it is better to enumerate once than to guess seven fixed names.
    """
    out = gh(["api", f"repos/{repo}/git/trees/HEAD?recursive=1",
              "--jq", '.tree[]|select(.type=="blob")|.path'])
    if not out:
        return []
    paths = [p for p in out.splitlines() if p.lower().endswith(TEXT_EXT)]
    paths.sort(key=lambda p: (-path_score(p), p))
    picked = [p for p in paths[:cap] if path_score(p) >= 20]
    # Many repositories publish their only subscription in README.md; it is
    # cheap to keep even though its path score is low.
    if "README.md" in paths and "README.md" not in picked:
        picked.append("README.md")
    return [(repo, p) for p in picked]


def parse_links(text: str, source: str,
                allow_custom_frontends: bool = False) -> list[dict]:
    out = []
    for u in re.findall(r'vless://[^\s"\'<>\\]+', text):
        try:
            p = urllib.parse.urlsplit(u)
            host = (p.hostname or "").lower()
            port = p.port or 443
        except (ValueError, UnicodeError):
            # Unbracketed IPv6 hosts and out-of-range ports make urlsplit's
            # lazy ``.port`` property raise; one bad public link must not abort
            # the whole discovery run.
            continue
        if not host:
            continue
        q = urllib.parse.parse_qs(p.query)
        sni = (q.get("sni", [""])[0] or "").lower()
        host_hdr = (q.get("host", [""])[0] or "").lower()
        is_cf = host.endswith(CF_SUFFIX)
        custom_front = (not is_cf and allow_custom_frontends
                        and (sni.endswith(CF_SUFFIX)
                             or host_hdr.endswith(CF_SUFFIX)))
        if not (is_cf or custom_front):
            continue
        uuid = (p.username or "").strip().lower()
        if len(uuid) < 30:
            continue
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
            "port": port,
            "uuid": uuid,
            "path": pathq,
            "sni": q.get("sni", [""])[0] or host,
            "host": q.get("host", [""])[0] or host,
            "src": source,
        })
    return out


def worker_endpoint(c: dict) -> tuple[str, str]:
    """Return the ``(CF endpoint, uuid)`` a link really targets.

    ``entry`` mode dials the pool key, not ``server``: two subscription rows
    that only differ in front IP (or edge port) produce the identical probe.
    The HTTP ``host`` names the Worker; SNI is the fallback when the published
    host is a custom domain.
    """
    uuid = (c.get("uuid") or "").lower()
    for field in ("host", "sni", "server"):
        name = (c.get(field) or "").lower()
        if name.endswith(CF_SUFFIX):
            return name, uuid
    return (c.get("server") or "").lower(), uuid


def identity_keys(c: dict) -> set[tuple[str, str]]:
    """Every name that can identify this Worker in inventory or ``seen``."""
    uuid = (c.get("uuid") or "").lower()
    return {((c.get(f) or "").lower(), uuid)
            for f in ("server", "host", "sni") if c.get(f)}


def one_per_worker(rows: list[dict]) -> list[dict]:
    """Collapse probes that would send the identical VLESS request.

    A Worker is identified by its CF endpoint (``host``/``sni``) and UUID;
    ``path`` stays in the key because a Worker panel can expose more than one
    valid route.  Prefer a direct ``*.workers.dev``/``*.pages.dev`` server so
    the inventory does not store a random front IP when a clean name exists.
    """
    groups: dict[tuple, list[dict]] = {}
    for c in rows:
        key = (*worker_endpoint(c), c.get("path") or "/")
        groups.setdefault(key, []).append(c)
    picked = []
    for group in groups.values():
        group.sort(key=lambda c: (
            0 if (c.get("server") or "").lower().endswith(CF_SUFFIX) else 1,
            PORT_PREF.index(c["port"]) if c["port"] in PORT_PREF else 99,
            c["port"],
            (c.get("server") or "").lower(),
        ))
        picked.append(group[0])
    return picked


def select_files(code_files: list[tuple[str, str]],
                 tree_files: list[tuple[str, str]],
                 max_code: int, max_tree: int) -> list[tuple[str, str]]:
    """Reserve fetch budget for both sources.

    Code search can return well over a thousand paths.  Appending tree files
    after that list and truncating the combined list would silently drop the
    whole repository-tree census, which is the second-best source.
    """
    code = list(dict.fromkeys(code_files))[:max(0, max_code)]
    tree = list(dict.fromkeys(tree_files))[:max(0, max_tree)]
    return code + tree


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
    ap.add_argument("--pages", type=int, default=3)
    ap.add_argument("--repos", type=int, default=60)
    ap.add_argument("--files-per-repo", type=int, default=15)
    ap.add_argument("--max-code-files", type=int, default=1000)
    ap.add_argument("--max-tree-files", type=int, default=700)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seen-ttl-days", type=int, default=14)
    ap.add_argument("--custom-frontends", action=argparse.BooleanOptionalAction,
                    default=True,
                    help="accept custom domains whose sni/host is a CF name")
    args = ap.parse_args()

    # Match every name a link can use for the same Worker: a front IP row must
    # not re-test a Worker already stored under its direct workers.dev name.
    known: set[tuple[str, str]] = set()
    for c in load_json(Path(args.instances), {}).get("instances", []):
        if c.get("uuid"):
            known |= identity_keys(c)
    now = time.time()
    seen_raw = load_json(Path(args.seen), {})
    seen: dict[str, dict] = seen_raw.get("seen", seen_raw)
    skip: set[tuple[str, str]] = set()
    for entry in seen.values():
        try:
            tested = float(entry.get("last_test", 0))
        except (TypeError, ValueError):
            tested = 0
        if now - tested <= args.seen_ttl_days * 86400 and entry.get("uuid"):
            skip |= identity_keys(entry)
    print(f"known inventory: {len(known)}, recently tested: {len(skip)}",
          flush=True)

    raw_by_src: Counter = Counter()
    found: dict[tuple, dict] = {}

    def add(text: str, src: str) -> None:
        for c in parse_links(text, src, args.custom_frontends):
            raw_by_src[src] += 1
            key = (c["server"], int(c["port"]), c["uuid"], c["path"])
            found.setdefault(key, c)

    code_files: list[tuple[str, str]] = []
    for q in CODE_QUERIES:
        got = code_search(q, max(1, args.pages))
        print(f"code {q!r}: {len(got)} files", flush=True)
        code_files += got
        time.sleep(7)

    repos: list[str] = []
    for q in REPO_QUERIES:
        got = repo_search(q, 50)
        print(f"repos {q!r}: {len(got)}", flush=True)
        repos += got
        time.sleep(3)
    repos = list(dict.fromkeys(repos))[: args.repos]
    print(f"repos to enumerate: {len(repos)}", flush=True)
    tree_files: list[tuple[str, str]] = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        per_repo = list(ex.map(
            lambda r: repo_tree_files(r, args.files_per_repo), repos))
    for repo, rows in zip(repos, per_repo):
        if rows:
            tree_files += rows
        else:
            tree_files += [(repo, p) for p in SUBSCRIPTION_PATHS]
    files = select_files(code_files, tree_files,
                         args.max_code_files, args.max_tree_files)
    print(f"files to fetch: {len(files)} "
          f"(code {len(code_files)}->{min(len(code_files), args.max_code_files)}, "
          f"tree {len(tree_files)}->{min(len(tree_files), args.max_tree_files)})",
          flush=True)

    def work(item):
        repo, path = item
        if path.lower().endswith(SKIP_EXT):
            return []
        text = fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/"
                     f"{urllib.parse.quote(path)}")
        return parse_links(text, f"github:{repo}", args.custom_frontends)

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for res in ex.map(work, files):
            for c in res:
                raw_by_src[c["src"]] += 1
                key = (c["server"], int(c["port"]), c["uuid"], c["path"])
                found.setdefault(key, c)

    for url in AGGREGATORS:
        text = fetch(url)
        add(text, "aggregator:" + url.rsplit("/", 1)[-1])
        print(f"agg {url.rsplit('/', 1)[-1]}: {len(text)}B", flush=True)

    rows = one_per_worker(list(found.values()))

    def is_known(c: dict) -> bool:
        return bool(identity_keys(c) & known)

    def is_skip(c: dict) -> bool:
        return bool(identity_keys(c) & skip)

    fresh = [c for c in rows if not is_known(c) and not is_skip(c)]
    fresh.sort(key=lambda c: (c["server"], c["uuid"], c["path"]))
    for c in fresh:
        c["id"] = candidate_id(c)
    fresh_by_src = Counter(c["src"] for c in fresh)
    doc = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scanned": len(found),
        "unique_workers": len(rows),
        "skipped_known": sum(1 for c in rows if is_known(c)),
        "skipped_seen": sum(
            1 for c in rows if is_skip(c) and not is_known(c)),
        "candidates": fresh,
        "source_stats": {
            "raw": dict(raw_by_src.most_common()),
            "fresh": dict(fresh_by_src.most_common()),
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False),
                              encoding="utf-8")
    print(f"new candidates: {len(fresh)} / scanned {len(found)}", flush=True)
    print("fresh by source:", flush=True)
    for src, count in fresh_by_src.most_common(12):
        print(f"  {count:4d}  {src}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
