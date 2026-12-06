#!/usr/bin/env python3
"""Merge cn-edgetunnel JSONL shards into a CSV and a markdown summary.

The report answers three questions, in this order:

1. how many keys actually carried a tunnel at all (``tunnel``)
2. how many of those landed on a Google HK property (``hk``)
3. how many hit the Google ``/sorry`` interstitial (``sorry``)

Failure reasons are bucketed so a worker-wide 429 is distinguishable from a
dead pool key: a dead key dies on the first request (``google=000``) while a
throttled worker keeps the tunnel up but fails later stages.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def load_rows(src: Path):
    rows, seen = [], set()
    for path in sorted(src.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            ident = (r.get("key"), r.get("worker"), r.get("mode"))
            if ident in seen:  # merge-multiple must not double count
                continue
            seen.add(ident)
            rows.append(r)
    return rows


def is_tunnel(r) -> bool:
    code = str(r.get("google_code") or "")
    return code.isdigit() and code not in ("000", "0000")


def reason(r) -> str:
    if r.get("error"):
        return str(r["error"]).split(" ", 1)[0][:24]
    if is_tunnel(r):
        return "ok"
    g = str(r.get("google") or "")
    if g.startswith("ERR"):
        return "curl_error"
    return "no_tunnel"


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "results")
    out_md = Path(sys.argv[2] if len(sys.argv) > 2 else "summary.md")
    rows = load_rows(src)

    total = len(rows)
    tunnel = sum(1 for r in rows if is_tunnel(r))
    ok = sum(1 for r in rows if r.get("ok"))
    hk = sum(1 for r in rows if r.get("hk"))
    sorry = sum(1 for r in rows if r.get("sorry"))
    blocked = sum(1 for r in rows if r.get("blocked"))
    reasons = Counter(reason(r) for r in rows)
    locs = Counter(r.get("loc") for r in rows if r.get("loc"))
    colos = Counter(r.get("colo") for r in rows if r.get("colo"))

    per = defaultdict(lambda: {"n": 0, "tunnel": 0, "ok": 0, "hk": 0, "sorry": 0, "blocked": 0})
    for r in rows:
        w = r.get("worker", "?")
        v = per[w]
        v["n"] += 1
        v["tunnel"] += is_tunnel(r)
        v["ok"] += bool(r.get("ok"))
        v["hk"] += bool(r.get("hk"))
        v["sorry"] += bool(r.get("sorry"))
        v["blocked"] += bool(r.get("blocked"))

    pct = lambda a, b: (a / b * 100) if b else 0.0

    out_md.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# CN edgetunnel full probe",
        "",
        f"- keys probed: **{total}**",
        f"- tunnel up: **{tunnel}** ({pct(tunnel, total):.1f}%)",
        f"- end-to-end ok: **{ok}** ({pct(ok, total):.1f}%)",
        f"- Google HK (.com.hk): **{hk}** ({pct(hk, tunnel):.1f}% of tunnels)",
        f"- Google /sorry: **{sorry}**",
        f"- Google search 429: **{blocked}**",
        "",
        "## Failure reasons",
        "",
        "| reason | keys |",
        "|---|---:|",
    ]
    for name, n in reasons.most_common():
        lines.append(f"| {name} | {n} |")

    lines += [
        "",
        "## Per worker",
        "",
        "| worker | keys | tunnel | tunnel% | ok | ok% | HK | sorry | 429 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for w in sorted(per):
        v = per[w]
        lines.append(
            f"| {w} | {v['n']} | {v['tunnel']} | {pct(v['tunnel'], v['n']):.1f}% "
            f"| {v['ok']} | {pct(v['ok'], v['n']):.1f}% | {v['hk']} | {v['sorry']} | {v['blocked']} |"
        )

    if locs:
        lines += ["", "## Egress country", "", "| loc | keys |", "|---|---:|"]
        for name, n in locs.most_common():
            lines.append(f"| {name} | {n} |")
    if colos:
        lines += ["", "## Cloudflare colo", "", "| colo | keys |", "|---|---:|"]
        for name, n in colos.most_common():
            lines.append(f"| {name} | {n} |")
    lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")

    csv_path = out_md.with_suffix(".csv")
    fields = ["key", "worker", "mode", "ok", "google", "google_code", "google_loc",
              "hk", "youtube", "yt_code", "search", "sorry", "blocked",
              "ip", "loc", "colo", "error"]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(rows)
    print(out_md.read_text(encoding="utf-8"))
    print("csv:", csv_path, "rows:", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
