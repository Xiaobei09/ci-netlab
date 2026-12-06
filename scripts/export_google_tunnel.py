#!/usr/bin/env python3
"""Convert edgetunnel e2e JSONL into the PCB ``google.tunnel.json`` sidecar.

The e2e probe (``edgetunnel_cn_probe.py``) stores one raw JSON row per
(pool key, worker, mode).  PCB consumes a compact sidecar with the same shape
as ``google.real_exit.json``: per-key verdicts plus a positive ``send_cn``
list.  This script is the producer side; ``plugins/google_tunnel.py`` and
``scripts/common.py`` in PCB are the consumer side.

Verdict rule (one sample per key):

* ``send_cn``  Location/final URL contains ``hkredirect`` or ``google.cn``
* ``hk``       Location/final URL contains ``.com.hk``
* ``captcha``  ``/sorry`` or a 429 search response
* ``clean``    Google answered with any other HTTP code
* ``dead``     no Google HTTP code (tunnel/edge failure)

The same key may be probed more than once (shard replay / retry); the
strongest verdict wins so a transient failure never masks a positive.

Coverage is measured against the **pool file contents**, not just its size:
rows for keys outside the pool (stale shards / pool drift) are ignored, so
``attempted`` can never exceed the real pool and mask a missing key.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

VERDICTS = ("send_cn", "hk", "captcha", "clean", "dead")
REACHABLE = ("send_cn", "hk", "clean")
RANK = {name: len(VERDICTS) - rank for rank, name in enumerate(VERDICTS)}


def classify(row: dict) -> str:
    """Map one probe row to a fixed verdict (first matching rule wins)."""
    loc = (row.get("google_loc") or "").lower()
    if "hkredirect" in loc or "google.cn" in loc:
        return "send_cn"
    if ".com.hk" in loc:
        return "hk"
    if row.get("sorry") is True:
        return "captcha"
    if str(row.get("search") or "").startswith("429"):
        return "captcha"
    code = str(row.get("google_code") or "")
    if not code.isdigit() or code in ("000", "0000"):
        return "dead"
    return "clean"


def read_rows(paths: list[str], mode: str = "entry") -> list[dict]:
    rows: list[dict] = []
    for path in paths:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict) or not row.get("key"):
                continue
            if mode and row.get("mode") not in (None, mode):
                continue
            rows.append(row)
    return rows


def coverage_ok(doc: dict, min_coverage: float = 1.0) -> bool:
    """Whether a sidecar's attempted/pool ratio clears the publish floor."""
    try:
        coverage = float(doc.get("coverage", 0.0))
    except (TypeError, ValueError):
        return False
    return coverage >= float(min_coverage)


def pool_keys(path: str | None) -> set[str]:
    """Unique pool keys (comments/blank lines stripped) for strict coverage."""
    if not path:
        return set()
    keys: set[str] = set()
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        key = line.split("#", 1)[0].strip()
        if key:
            keys.add(key)
    return keys


def pool_size(path: str | None) -> int:
    return len(pool_keys(path))


def send_cn_row(key: str, row: dict) -> dict:
    out = {
        "key": key,
        "verdict": "send_cn",
        "worker": row.get("worker") or "",
        "status": row.get("google_code"),
        "location": (row.get("google_loc") or "")[:300],
    }
    for src, dst in (("loc", "exit_cc"), ("colo", "colo")):
        value = row.get(src)
        if isinstance(value, str) and value:
            out[dst] = value
    return out


def build_doc(
    rows: list[dict],
    *,
    now: float | None = None,
    run_id: str = "",
    pool: int = 0,
    mode: str = "entry",
    pool_keys: set[str] | None = None,
) -> dict:
    """Aggregate raw rows into the sidecar document (pure function).

    ``pool_keys`` (the actual pool file contents) makes coverage strict: rows
    for keys outside the pool are ignored, so a stale/extra shard row can
    never inflate ``attempted`` past a partially-probed pool.
    """
    best: dict[str, tuple[int, str, dict]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        if mode and row.get("mode") not in (None, mode):
            continue
        key = row.get("key")
        if not isinstance(key, str) or not key:
            continue
        if pool_keys is not None and key not in pool_keys:
            continue
        verdict = classify(row)
        rank = RANK[verdict]
        cur = best.get(key)
        if cur is None or rank > cur[0]:
            best[key] = (rank, verdict, row)

    counts: Counter[str] = Counter()
    by_worker: dict[str, Counter[str]] = defaultdict(Counter)
    send_cn: list[dict] = []
    hk: list[dict] = []
    for key, (_rank, verdict, row) in sorted(best.items()):
        counts[verdict] += 1
        by_worker[str(row.get("worker") or "?")][verdict] += 1
        if verdict == "send_cn":
            send_cn.append(send_cn_row(key, row))
        elif verdict == "hk":
            hk.append({"key": key, "verdict": "hk",
                       "location": (row.get("google_loc") or "")[:300]})

    attempted = len(best)
    reachable = sum(counts[name] for name in REACHABLE)
    ts = int(now if now is not None else time.time())
    total = len(pool_keys) if pool_keys is not None else pool
    return {
        "version": 1,
        "source": "ci-netlab/edgetunnel-e2e",
        "mode": mode,
        "ts": ts,
        "ts_iso": datetime.fromtimestamp(ts, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"),
        "run_id": str(run_id),
        "pool": total or attempted,
        "attempted": attempted,
        "reachable": reachable,
        "coverage": round(min(1.0, attempted / total), 6) if total else 1.0,
        "verdicts": {name: counts.get(name, 0) for name in VERDICTS},
        "send_cn": send_cn,
        "hk": hk,
        "by_worker": {
            worker: {name: bucket.get(name, 0) for name in VERDICTS}
            for worker, bucket in sorted(by_worker.items())
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", nargs="+", required=True,
                    help="probe JSONL files (shell glob is fine)")
    ap.add_argument("--out", default="dist/google.tunnel.json")
    ap.add_argument("--pool", default="", help="full CN pool file (coverage)")
    ap.add_argument("--pool-size", type=int, default=0)
    ap.add_argument("--run-id", default="")
    ap.add_argument("--mode", default="entry")
    ap.add_argument("--min-coverage", type=float, default=1.0,
                    help="refuse to write a sidecar below attempted/pool "
                         "(default 1.0 = every CN-reachable key probed)")
    args = ap.parse_args()

    if (not isinstance(args.min_coverage, (int, float))
            or isinstance(args.min_coverage, bool)
            or not 0.0 <= float(args.min_coverage) <= 1.0):
        print(f"--min-coverage must be 0..1: {args.min_coverage!r}",
              file=sys.stderr)
        return 2
    if args.min_coverage > 0 and not (args.pool or args.pool_size):
        print("--pool or --pool-size is required for the coverage gate",
              file=sys.stderr)
        return 2

    rows = read_rows(args.results, args.mode)
    if not rows:
        print("no rows", file=sys.stderr)
        return 2
    keys = pool_keys(args.pool) if args.pool else None
    pool = len(keys) if keys is not None else (args.pool_size or 0)
    doc = build_doc(rows, run_id=args.run_id, pool=pool, mode=args.mode,
                    pool_keys=keys)
    if not coverage_ok(doc, args.min_coverage):
        print(
            f"coverage {doc['coverage']:.4%} < {args.min_coverage:.0%} "
            f"(attempted={doc['attempted']} pool={doc['pool']}); "
            f"refusing to write {args.out}",
            file=sys.stderr,
        )
        return 3
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    v = doc["verdicts"]
    print(f"{out}: keys={doc['attempted']} pool={doc['pool']} "
          f"coverage={doc['coverage']} send_cn={v['send_cn']} hk={v['hk']} "
          f"clean={v['clean']} captcha={v['captcha']} dead={v['dead']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
