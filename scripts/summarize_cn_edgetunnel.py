#!/usr/bin/env python3
"""Merge cn-edgetunnel JSONL shards into a CSV and a markdown summary."""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
    out_md = Path(sys.argv[2] if len(sys.argv) > 2 else "summary.md")
    rows = []
    for path in sorted(src.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    total = len(rows)
    ok = sum(1 for r in rows if r.get("ok"))
    hk = sum(1 for r in rows if r.get("hk"))
    sorry = sum(1 for r in rows if r.get("sorry"))
    per = defaultdict(lambda: {"n": 0, "ok": 0, "hk": 0, "sorry": 0})
    for r in rows:
        w = r.get("worker", "?")
        per[w]["n"] += 1
        per[w]["ok"] += bool(r.get("ok"))
        per[w]["hk"] += bool(r.get("hk"))
        per[w]["sorry"] += bool(r.get("sorry"))

    out_md.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# CN edgetunnel full probe",
        "",
        f"- total keys: **{total}**",
        f"- tunnel ok: **{ok}** ({ok/total*100:.1f}%)" if total else "- tunnel ok: 0",
        f"- HK (.com.hk): **{hk}**",
        f"- /sorry: **{sorry}**",
        "",
        "## Per worker",
        "",
        "| worker | keys | ok | ok% | HK | sorry |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for w in sorted(per):
        v = per[w]
        pct = v["ok"] / v["n"] * 100 if v["n"] else 0
        lines.append(f"| {w} | {v['n']} | {v['ok']} | {pct:.1f}% | {v['hk']} | {v['sorry']} |")
    lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")

    csv_path = out_md.with_suffix(".csv")
    fields = ["key", "worker", "mode", "ok", "google", "google_code", "google_loc",
              "hk", "youtube", "search", "sorry", "ip", "loc", "colo", "error"]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(rows)
    print(out_md.read_text(encoding="utf-8"))
    print("csv:", csv_path, "rows:", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
