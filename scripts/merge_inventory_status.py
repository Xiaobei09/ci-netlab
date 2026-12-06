#!/usr/bin/env python3
"""Apply subscription-verification statuses to the freshest inventory.

The CN e2e job restores ``data/instances.json`` when it starts, probes for
tens of minutes, and then writes the result back to the ``state`` branch.
Meanwhile a discovery run may have added rows or re-verified existing ones.
Copying the e2e snapshot over state would drop those rows and could demote a
node that discovery verified more recently.

This merge keeps every row from the freshly fetched state and only applies a
snapshot record when its ``last_test`` is at least as new as the fresh row.
Rows that the snapshot knows about but fresh state does not are appended, so
a concurrent discovery merge cannot lose either side.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from merge_instances import key_of, parse_seen_time


def merge_snapshot(fresh: list[dict],
                   snapshot: list[dict]) -> tuple[list[dict], dict]:
    """Return ``fresh`` rows with newer snapshot statuses applied."""
    merged = [dict(c) for c in fresh]
    index = {key_of(c): i for i, c in enumerate(merged) if c.get("uuid")}
    applied = appended = kept_newer = 0
    for snap in snapshot:
        if not snap.get("uuid"):
            continue
        k = key_of(snap)
        i = index.get(k)
        if i is None:
            merged.append(dict(snap))
            index[k] = len(merged) - 1
            appended += 1
            continue
        cur = merged[i]
        if (parse_seen_time(snap.get("last_test"))
                < parse_seen_time(cur.get("last_test"))):
            kept_newer += 1
            continue
        for f in ("name", "server", "port", "uuid", "path", "sni", "host",
                  "src", "status", "last_ok", "last_test", "verified_via",
                  "trace"):
            if snap.get(f) is not None:
                cur[f] = snap[f]
        applied += 1
    return merged, {"applied": applied, "appended": appended,
                    "kept_newer": kept_newer, "total": len(merged)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh", required=True)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    fresh_doc = json.loads(Path(args.fresh).read_text(encoding="utf-8"))
    snap_doc = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    rows, stats = merge_snapshot(fresh_doc.get("instances", []),
                                 snap_doc.get("instances", []))
    fresh_ts = parse_seen_time(fresh_doc.get("updated_at"))
    snap_ts = parse_seen_time(snap_doc.get("updated_at"))
    doc = dict(fresh_doc)
    doc["updated_at"] = (snap_doc.get("updated_at") if snap_ts > fresh_ts
                         else fresh_doc.get("updated_at"))
    doc["instances"] = rows
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"inventory status merge: {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
