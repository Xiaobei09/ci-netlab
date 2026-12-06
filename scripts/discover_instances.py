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
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# R2283: the first round showed that GitHub code search is the only source that
# produces fresh Worker links.  Broad plain-term queries and narrow quoted
# fingerprints both help; the latter were briefly dropped after one run where
# every query returned 0, then restored when an earlier run showed 56-100 files
# each.  A zero page is retried before it is treated as a zero-yield run.
CODE_QUERIES = [
    '"workers.dev" "vless" "ws"',
    '"pages.dev" "vless" "ws"',
    '"proxyip" "workers.dev"',
    # Narrow quoted fingerprints were restored after a re-audit: run
    # 47602396614 returned 56-100 files for each of these four, while run
    # 47605492581 returned 0 for every query that minute.  A zero page is
    # transient search-API behaviour, not proof the scheme is tokenized away.
    '"vless://" "cfnew"',
    '"vless://" "edgetunnel"',
    '"vless://" "ed=2560"',
    '"vless://" "proxyip"',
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
    # ``path`` is part of the VLESS request, so two routes that differ only
    # by path are distinct probes and need distinct ids.  Without it, all path
    # variants of one worker hash to the same shard and are indistinguishable
    # in the verified artifacts.
    raw = (f"{c['server']}|{int(c['port'])}|{c['uuid']}|"
           f"{c.get('path') or '/'}")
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


#: GitHub code search serves at most 1000 results (10 pages) per query.
CODE_MAX_RESULTS = 1000
CODE_MAX_PAGES = 10


def expected_pages(total: int, pages: int) -> int:
    """Number of pages a query can still serve, bounded by ``pages``."""
    if total <= 0:
        return 1
    return max(1, min(pages, CODE_MAX_PAGES,
                      (min(total, CODE_MAX_RESULTS) + 99) // 100))


@dataclass
class CodeSearch:
    items: list[tuple[str, str, str]] = field(default_factory=list)
    total: int | None = None
    #: Pages that failed after all retries while still inside ``total``.
    missed: list[int] = field(default_factory=list)


def code_page(query: str, page: int,
              deadline: float | None = None
              ) -> tuple[list[tuple[str, str, str]], int | None]:
    """Fetch one page, returning ``(items, total_count)``.

    ``total_count`` comes from GitHub itself, so an empty page inside the
    reported range is a transient failure rather than the end of the results.
    ``None`` means the request never succeeded and the page needs a retry.
    """
    for attempt in range(3):
        out = gh(["api", "-X", "GET", "search/code", "-f", f"q={query}",
                  "-f", "per_page=100", "-f", f"page={page}",
                  "--jq", '.total_count as $t | "#total\t\\($t)", '
                          '(.items[]|.repository.full_name+"\t"+.path+"\t"'
                          '+(.repository.pushed_at // ""))'])
        got: list[tuple[str, str, str]] = []
        total: int | None = None
        for x in out.splitlines():
            if x.startswith("#total\t"):
                try:
                    total = int(x.split("\t", 1)[1])
                except ValueError:
                    total = None
                continue
            parts = x.split("\t", 2)
            if len(parts) >= 2 and "/" in parts[0]:
                got.append((parts[0], parts[1],
                            parts[2] if len(parts) > 2 else ""))
        if total is not None or got:
            return got, total
        if attempt < 2:
            if deadline is not None and time.monotonic() > deadline:
                break
            wait = 15 * (attempt + 1)
            print(f"code {query!r} page {page}: empty, retry in {wait}s",
                  flush=True)
            time.sleep(wait)
    return [], None


def code_search(query: str, pages: int,
                deadline: float | None = None) -> CodeSearch:
    """Collect ``(repo, path, pushed_at)`` hits across the query's pages.

    GitHub sometimes answers with an empty page (secondary limit or search
    timeout).  Two retries (15s/30s) tell that apart from a genuinely empty
    result; ``total_count`` then says whether the page was expected at all.
    A still-empty page inside the expected range is recorded in ``missed`` so
    the caller can retry just that page after a cool-down, instead of losing
    the rest of the query.  ``deadline`` is a ``time.monotonic()`` value; once
    passed, paging and retries stop so the job still uploads a partial
    candidate list instead of timing out.
    """
    res = CodeSearch()
    for page in range(1, pages + 1):
        if page > 1 and deadline is not None and time.monotonic() > deadline:
            print(f"code {query!r}: budget exhausted at page {page}",
                  flush=True)
            break
        got, total = code_page(query, page, deadline)
        res.items += got
        if total is not None:
            # Keep the largest total seen: a transient low count must not
            # shorten the query and drop pages that still have results.
            res.total = total if res.total is None else max(res.total, total)
        if page == 1 and not got and total is None:
            res.missed.append(page)
            break
        if res.total is not None:
            last = expected_pages(res.total, pages)
            if not got and res.total > 0 and page <= last:
                res.missed.append(page)
            if page >= last:
                break
        else:
            if not got:
                res.missed.append(page)
                break
            if len(got) < 100:
                break
        time.sleep(7)
    return res


def repo_search(query: str, limit: int) -> list[tuple[str, str]]:
    """Return ``(full_name, pushed_at)`` for each repository-search hit."""
    out = gh(["api", "-X", "GET", "search/repositories", "-f", f"q={query}",
              "-f", "sort=updated", "-f", f"per_page={limit}",
              "--jq", '.items[]|.full_name+"\t"+(.pushed_at // "")'])
    rows = []
    for x in out.splitlines():
        if "\t" in x:
            repo, pushed = x.split("\t", 1)
            if "/" in repo:
                rows.append((repo, pushed))
    return rows


def repo_pushed_dates(repos: list[str], cap: int) -> dict[str, str]:
    """Fetch ``pushed_at`` for repos whose search hit did not include it.

    Code-search results carry no repository metadata, yet a recently pushed
    repo is a strong liveness signal.  ``cap`` bounds the extra core API calls
    so discovery still fits the hourly token limit.
    """
    wanted = [r for r in dict.fromkeys(repos) if r][:max(0, cap)]
    if not wanted:
        return {}

    def one(repo: str) -> tuple[str, str]:
        out = gh(["api", f"repos/{repo}", "--jq", '.pushed_at // ""'])
        return repo, out.strip().splitlines()[0] if out.strip() else ""

    dates: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for repo, pushed in ex.map(one, wanted):
            if pushed:
                dates[repo] = pushed
    return dates


def fill_push_dates(files: list[tuple], cap: int) -> list[tuple]:
    """Attach the repo push date to every fetch row that lacks one."""
    missing = Counter(repo for repo, _path, pushed in files if not pushed)
    dates = repo_pushed_dates(list(missing), cap)
    return [(repo, path, pushed or dates.get(repo, ""))
            for repo, path, pushed in files]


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


def parse_epoch(value) -> float:
    """Parse an ISO-8601 string or numeric epoch; 0.0 when unusable."""
    if isinstance(value, (int, float)):
        return float(value)
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(
            str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _age_days(pushed_at: str) -> float | None:
    ts = parse_epoch(pushed_at)
    if not ts:
        return None
    return (datetime.now(timezone.utc).timestamp() - ts) / 86400


def seen_keys(seen: dict, ttl_days: int,
              now: float) -> set[tuple[str, str]]:
    """Identities tested within the TTL.

    ``merge_instances.py`` writes ``last_test`` as ISO-8601, while older state
    files used a numeric epoch.  Parsing both is what makes the skip rule real;
    a bare ``float(last_test)`` silently dropped every ISO row.
    """
    skip: set[tuple[str, str]] = set()
    for entry in seen.values():
        tested = parse_epoch(entry.get("last_test", 0))
        if tested and now - tested <= ttl_days * 86400 and entry.get("uuid"):
            skip |= identity_keys(entry)
    return skip


def candidate_score(c: dict) -> int:
    """Rank a fresh candidate before spending verification budget on it.

    Direct Worker names, links repeated across front IPs/sources, edgetunnel
    path hints, and recently pushed repositories are the cheap signals that
    separate live subscriptions from stale aggregator dumps.
    """
    score = 0
    if (c.get("server") or "").lower().endswith(CF_SUFFIX):
        score += 25
    occurrences = int(c.get("occurrences") or 1)
    if occurrences >= 2:
        score += 10
    if occurrences >= 5:
        score += 10
    if int(c.get("source_count") or 1) >= 2:
        score += 10
    path = (c.get("path") or "").lower()
    for hint in ("ed=2560", "ed=2048", "proxyip", "edgetunnel", "cfnew"):
        if hint in path:
            score += 4
    age = _age_days(c.get("repo_pushed_at") or "")
    if age is not None:
        if age <= 30:
            score += 15
        elif age <= 90:
            score += 8
        elif age <= 365:
            score += 3
    return score


def select_candidates(rows: list[dict], max_total: int,
                      max_per_source: int) -> list[dict]:
    """Take the highest-scoring rows without letting one source monopolize.

    Rows left out are not lost: they stay unseen, so a later run ranks them
    again after the selected ones have moved into the inventory/seen set.
    """
    ranked = sorted(rows, key=lambda c: (
        -candidate_score(c), c["server"], c["uuid"], c["path"]))
    if max_total <= 0:
        return ranked
    picked: list[dict] = []
    per_source: Counter = Counter()
    for c in ranked:
        if len(picked) >= max_total:
            break
        src = c["src"]
        if max_per_source > 0 and per_source[src] >= max_per_source:
            continue
        picked.append(c)
        per_source[src] += 1
    return picked


def interleave(batches: list[list[tuple]]) -> list[tuple]:
    """Round-robin the per-query hits so one broad query cannot starve others.

    ``select_files`` keeps only the first 2000 code-search rows.  Concatenating
    queries in order lets the first three broad queries consume that budget and
    drop every later fingerprint, so take each query's best row before any
    query's second row.
    """
    out: list[tuple] = []
    for i in range(max((len(b) for b in batches), default=0)):
        for batch in batches:
            if i < len(batch):
                out.append(batch[i])
    return out


def empty_queries(counts: dict[str, int],
                  queries: list[str]) -> list[str]:
    """Queries that ran in the first pass but produced no files."""
    return [q for q in queries if q in counts and counts[q] == 0]


def select_files(code_files: list[tuple],
                 tree_files: list[tuple],
                 max_code: int, max_tree: int) -> list[tuple]:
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
    ap.add_argument("--pages", type=int, default=5)
    ap.add_argument("--repos", type=int, default=120)
    ap.add_argument("--repos-per-query", type=int, default=100)
    ap.add_argument("--files-per-repo", type=int, default=20)
    ap.add_argument("--max-code-files", type=int, default=2000)
    ap.add_argument("--max-tree-files", type=int, default=1200)
    ap.add_argument("--max-candidates", type=int, default=3000)
    ap.add_argument("--max-per-source", type=int, default=600)
    ap.add_argument("--max-repo-metadata", type=int, default=300)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seen-ttl-days", type=int, default=14)
    ap.add_argument("--code-budget", type=int, default=1500)
    ap.add_argument("--retry-pages", type=int, default=12)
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
    skip = seen_keys(seen, args.seen_ttl_days, now)
    print(f"known inventory: {len(known)}, recently tested: {len(skip)}",
          flush=True)

    raw_by_src: Counter = Counter()
    found: dict[tuple, dict] = {}
    occurrences: Counter = Counter()
    sources: dict[tuple, set[str]] = {}

    def note(c: dict) -> None:
        endpoint_key = (*worker_endpoint(c), c["path"])
        occurrences[endpoint_key] += 1
        sources.setdefault(endpoint_key, set()).add(c["src"])

    def add(text: str, src: str) -> None:
        for c in parse_links(text, src, args.custom_frontends):
            raw_by_src[src] += 1
            key = (c["server"], int(c["port"]), c["uuid"], c["path"])
            found.setdefault(key, c)
            note(c)

    code_batches: list[list[tuple]] = []
    code_query_files: dict[str, int] = {}
    missed_by_query: dict[str, list[int]] = {}
    search_deadline = time.monotonic() + max(0, args.code_budget)
    for q in CODE_QUERIES:
        if time.monotonic() > search_deadline:
            print("code-search budget exhausted; skipping remaining queries",
                  flush=True)
            break
        res = code_search(q, max(1, args.pages), deadline=search_deadline)
        print(f"code {q!r}: {len(res.items)} files"
              + (f", missed pages {res.missed}" if res.missed else ""),
              flush=True)
        code_query_files[q] = len(res.items)
        code_batches.append(res.items)
        if res.missed:
            missed_by_query[q] = res.missed
        time.sleep(7)
    retry = empty_queries(code_query_files, CODE_QUERIES)
    missed = {q: p for q, p in missed_by_query.items()
              if p and q not in retry}
    missed_count = sum(len(v) for v in missed.values())
    if (retry or missed_count) and time.monotonic() + 30 <= search_deadline:
        print(f"second pass: {len(retry)} empty queries, "
              f"{missed_count} missed pages", flush=True)
        time.sleep(30)
        # Run 47660009229 hit this cap after eight of ten re-runs and never
        # reached the page-retry pass, although the overall code budget still
        # had room.  Let the second pass use the remaining budget; the code
        # budget itself keeps the tree census and fetches safe.
        second_deadline = min(search_deadline, time.monotonic() + 900)
        budget = max(0, args.retry_pages)

        def retry_pages(pages: dict[str, list[int]]) -> None:
            """Spend the bounded page budget on pages ``total_count`` proved."""
            nonlocal budget
            for q, plist in pages.items():
                recovered: list[tuple] = []
                for page in plist:
                    if budget <= 0 or time.monotonic() > second_deadline:
                        break
                    got, _total = code_page(q, page, second_deadline)
                    budget -= 1
                    print(f"code {q!r} page {page} second pass: "
                          f"{len(got)} files", flush=True)
                    recovered += got
                    time.sleep(7)
                if recovered:
                    code_query_files[q] += len(recovered)
                    code_batches.append(recovered)
                if budget <= 0 or time.monotonic() > second_deadline:
                    return

        # Run 47666023108 used the whole 900s window on eleven empty-query
        # re-runs, leaving 150s for the page pass: only three of twelve pages
        # were retried.  A page inside ``total_count`` is a near-certain
        # recovery, while a re-run is speculative, so spend the bounded page
        # budget first.  Run 47660009229 never reached this pass at all.
        retry_pages(missed)
        later: dict[str, list[int]] = {}
        for q in retry:
            if time.monotonic() > second_deadline:
                print("code-search budget exhausted in second pass",
                      flush=True)
                break
            res = code_search(q, max(1, args.pages),
                              deadline=second_deadline)
            print(f"code {q!r} second pass: {len(res.items)} files"
                  + (f", missed pages {res.missed}" if res.missed else ""),
                  flush=True)
            if res.items:
                code_query_files[q] = len(res.items)
                code_batches.append(res.items)
            # Page 1 was just attempted with the inline 15s/30s retries, so
            # retrying it immediately again only burns the page budget.
            deeper = [p for p in res.missed if p > 1]
            if deeper:
                later.setdefault(q, []).extend(deeper)
            time.sleep(7)
        retry_pages(later)
        if budget <= 0:
            print(f"page-retry budget used up ({args.retry_pages})",
                  flush=True)
    code_files = interleave(code_batches)

    repo_meta: dict[str, str] = {}
    for q in REPO_QUERIES:
        got = repo_search(q, max(1, args.repos_per_query))
        print(f"repos {q!r}: {len(got)}", flush=True)
        for repo, pushed in got:
            repo_meta.setdefault(repo, pushed)
        time.sleep(3)
    repos = list(repo_meta.items())[: args.repos]
    print(f"repos to enumerate: {len(repos)}", flush=True)

    def tree_for(item: tuple[str, str]) -> list[tuple[str, str, str]]:
        repo, pushed = item
        rows = repo_tree_files(repo, args.files_per_repo)
        if not rows:
            rows = [(repo, p) for p in SUBSCRIPTION_PATHS]
        return [(r, p, pushed) for r, p in rows]

    tree_files: list[tuple[str, str, str]] = []
    with ThreadPoolExecutor(max_workers=6) as ex:
        for rows in ex.map(tree_for, repos):
            tree_files += rows
    files = select_files(code_files, tree_files,
                         args.max_code_files, args.max_tree_files)
    files = fill_push_dates(files, args.max_repo_metadata)
    print(f"files to fetch: {len(files)} "
          f"(code {len(code_files)}->{min(len(code_files), args.max_code_files)}, "
          f"tree {len(tree_files)}->{min(len(tree_files), args.max_tree_files)})",
          flush=True)

    def work(item):
        repo, path, pushed = item
        if path.lower().endswith(SKIP_EXT):
            return []
        text = fetch(f"https://raw.githubusercontent.com/{repo}/HEAD/"
                     f"{urllib.parse.quote(path)}")
        rows = parse_links(text, f"github:{repo}", args.custom_frontends)
        for c in rows:
            c["repo_pushed_at"] = pushed
        return rows

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for res in ex.map(work, files):
            for c in res:
                raw_by_src[c["src"]] += 1
                key = (c["server"], int(c["port"]), c["uuid"], c["path"])
                found.setdefault(key, c)
                note(c)

    for url in AGGREGATORS:
        text = fetch(url)
        add(text, "aggregator:" + url.rsplit("/", 1)[-1])
        print(f"agg {url.rsplit('/', 1)[-1]}: {len(text)}B", flush=True)

    rows = one_per_worker(list(found.values()))
    for c in rows:
        endpoint_key = (*worker_endpoint(c), c["path"])
        c["occurrences"] = occurrences[endpoint_key]
        c["source_count"] = len(sources.get(endpoint_key, ()))

    def is_known(c: dict) -> bool:
        return bool(identity_keys(c) & known)

    def is_skip(c: dict) -> bool:
        return bool(identity_keys(c) & skip)

    fresh = [c for c in rows if not is_known(c) and not is_skip(c)]
    selected = select_candidates(fresh, args.max_candidates,
                                 args.max_per_source)
    for c in selected:
        c["id"] = candidate_id(c)
    fresh_by_src = Counter(c["src"] for c in selected)
    deferred = len(fresh) - len(selected)
    doc = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scanned": len(found),
        "unique_workers": len(rows),
        "skipped_known": sum(1 for c in rows if is_known(c)),
        "skipped_seen": sum(
            1 for c in rows if is_skip(c) and not is_known(c)),
        "fresh_total": len(fresh),
        "deferred": deferred,
        "candidates": selected,
        "source_stats": {
            "raw": dict(raw_by_src.most_common()),
            "fresh_total": dict(Counter(c["src"] for c in fresh).most_common()),
            "selected": dict(fresh_by_src.most_common()),
            "code_query_files": code_query_files,
            "files": {
                "code_hits": len(code_files),
                "tree_hits": len(tree_files),
                "fetched": len(files),
            },
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(doc, indent=1, ensure_ascii=False),
                              encoding="utf-8")
    print(f"new candidates: {len(selected)} selected / {len(fresh)} fresh / "
          f"{len(found)} scanned ({deferred} deferred)", flush=True)
    print("selected by source:", flush=True)
    for src, count in fresh_by_src.most_common(12):
        print(f"  {count:4d}  {src}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
