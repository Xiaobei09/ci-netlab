#!/usr/bin/env python3
"""Merge discovery verification shards into the reusable instance inventory.

Persists three files (pushed by CI to the ``state`` branch):

  * ``data/instances.json``            full inventory (active + known-dead)
  * ``data/validated-instances.json``  active only, consumed by the next probe
  * ``data/seen-candidates.json``      recently tested candidates (dedupe)

A verified worker is upserted as active.  A failed candidate only lands in the
seen list, so a dead domain is not retested every day but also does not pollute
the inventory.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


def load(path: str, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def key_of(c: dict) -> tuple:
    # Worker identity is case-insensitive; public links occasionally publish
    # an upper-case UUID for a node already present in lower case.
    return (c["server"].lower(), int(c["port"]), c["uuid"].lower())


def worker_host(c: dict) -> str:
    """The Worker name a front IP or custom domain ultimately dials."""
    return ((c.get("sni") or c.get("host") or c.get("server") or "")
            .lower())


def parse_seen_time(value) -> float:
    """Parse a ``seen`` timestamp, accepting ISO-8601 and epoch numbers.

    Older state files mixed both forms.  A value that cannot be parsed is
    treated as expired so it cannot pin a dead candidate forever.
    """
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        # Also accept fractional seconds and numeric offsets, which older
        # state exports used.
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (TypeError, ValueError):
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verified", default="dist/verified-*.json")
    ap.add_argument("--instances", default="state/data/instances.json")
    ap.add_argument("--seen", default="state/data/seen-candidates.json")
    ap.add_argument("--out-instances", default="out/data/instances.json")
    ap.add_argument("--out-validated", default="out/data/validated-instances.json")
    ap.add_argument("--out-seen", default="out/data/seen-candidates.json")
    ap.add_argument("--seen-ttl-days", type=int, default=14)
    ap.add_argument("--seen-cap", type=int, default=5000)
    args = ap.parse_args()

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    inv_doc = load(args.instances, {})
    inventory = {key_of(c): c for c in inv_doc.get("instances", []) if c.get("uuid")}
    existing_keys = set(inventory)
    seen_doc = load(args.seen, {})
    seen = dict(seen_doc.get("seen", seen_doc))
    print(f"existing inventory: {len(inventory)}, seen: {len(seen)}")

    files = sorted(glob.glob(args.verified))
    if not files:
        print("no verified shards", file=sys.stderr)
        return 2
    added = refreshed = failed = 0
    for path in files:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        for c in doc.get("ok", []):
            c["server"] = c["server"].lower()
            c["uuid"] = c["uuid"].lower()
            k = key_of(c)
            rec = inventory.get(k, {})
            for f in ("name", "server", "port", "uuid", "path", "sni",
                      "host", "src"):
                if f == "name" and rec.get("name"):
                    continue
                if c.get(f) is not None:
                    rec[f] = c.get(f)
            rec["status"] = "active"
            rec["last_ok"] = now
            rec["last_test"] = now
            rec["verified_via"] = "discovery"
            if c.get("trace"):
                rec["trace"] = c["trace"]
            inventory[k] = rec
            seen[f"{c['server'].lower()}|{int(c['port'])}|{c['uuid'].lower()}"] = {
                "server": c["server"].lower(), "port": int(c["port"]),
                "uuid": c["uuid"].lower(), "last_test": now, "result": "ok",
                "host": (c.get("host") or "").lower(),
                "sni": (c.get("sni") or "").lower()}
            added += k not in existing_keys
            refreshed += 1
        for c in doc.get("dead", []):
            c["server"] = c["server"].lower()
            c["uuid"] = c["uuid"].lower()
            k = key_of(c)
            if k in inventory and inventory[k].get("status") == "active":
                # A previously active worker that now failed discovery is not
                # demoted here: the subscription round-trip is the authority
                # for removal, and a single pool-key failure is weak evidence.
                continue
            seen[f"{c['server'].lower()}|{int(c['port'])}|{c['uuid'].lower()}"] = {
                "server": c["server"].lower(), "port": int(c["port"]),
                "uuid": c["uuid"].lower(), "last_test": now, "result": "dead",
                "host": (c.get("host") or "").lower(),
                "sni": (c.get("sni") or "").lower()}
            failed += 1

    # prune seen
    cutoff = time.time() - args.seen_ttl_days * 86400
    kept = {}
    for k, v in seen.items():
        if parse_seen_time(v.get("last_test")) >= cutoff:
            kept[k] = v
    if len(kept) > args.seen_cap:
        # ``last_test`` can be ISO-8601 or a numeric epoch in older state;
        # sorting the raw values would raise TypeError on a mixed dict.
        kept = dict(sorted(kept.items(),
                           key=lambda kv: parse_seen_time(
                               kv[1].get("last_test", 0)),
                           reverse=True)[: args.seen_cap])
    seen = kept

    # Generated names come from per-shard verification, so the same worker on
    # two ports can collide across shards.  Keep existing names stable and
    # uniquify only the newly added entries.
    used = {c.get("name") for k, c in inventory.items()
            if k in existing_keys and c.get("name")}
    for k in sorted(inventory):
        if k in existing_keys:
            continue
        c = inventory[k]
        name = c.get("name") or "cf"
        while name in used:
            name += "x"
        c["name"] = name
        used.add(name)

    active = [c for c in inventory.values() if c.get("status") == "active"]
    active.sort(key=lambda c: c["name"])
    dead = [c for c in inventory.values() if c.get("status") != "active"]
    all_inst = active + dead

    docs = {
        args.out_instances: {
            "updated_at": now,
            "source": "discovery+subscription",
            "instances": all_inst,
        },
        args.out_validated: {
            "updated_at": now,
            "source": "discovery-verify",
            "instances": active,
        },
        args.out_seen: {"updated_at": now, "seen": seen},
    }
    for path, doc in docs.items():
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")

    workers = {worker_host(c) for c in active}
    print(f"verified {refreshed} (new {added}), dead {failed}, "
          f"active {len(active)} nodes / {len(workers)} distinct workers, "
          f"inventory {len(all_inst)}, seen {len(seen)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
