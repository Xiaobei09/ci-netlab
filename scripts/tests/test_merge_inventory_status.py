#!/usr/bin/env python3
"""Tests for merging a subscription snapshot into fresh inventory state."""
from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import merge_inventory_status as S  # noqa: E402

UUID = "12345678-1234-1234-1234-123456789012"
UUID2 = "87654321-4321-4321-4321-210987654321"


def iso(days_ago: float = 0) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def row(server: str, uuid: str = UUID, **extra) -> dict:
    base = {"name": server.split(".")[0], "server": server, "port": 443,
            "uuid": uuid, "path": "/", "sni": server, "host": server}
    base.update(extra)
    return base


class TestMergeSnapshot(unittest.TestCase):
    def test_newer_snapshot_status_is_applied(self):
        fresh = [row("a.workers.dev", status="active", last_ok=iso(2),
                     last_test=iso(2))]
        snap = [row("a.workers.dev", status="dead", last_ok=iso(2),
                    last_test=iso(0))]
        merged, stats = S.merge_snapshot(fresh, snap)
        self.assertEqual(merged[0]["status"], "dead")
        self.assertEqual(stats["applied"], 1)

    def test_older_snapshot_does_not_clobber_newer_state(self):
        fresh = [row("a.workers.dev", status="active", last_ok=iso(0),
                     last_test=iso(0))]
        snap = [row("a.workers.dev", status="dead", last_test=iso(3))]
        merged, stats = S.merge_snapshot(fresh, snap)
        self.assertEqual(merged[0]["status"], "active")
        self.assertEqual(stats["kept_newer"], 1)
        self.assertEqual(stats["applied"], 0)

    def test_discovery_row_missing_from_snapshot_survives(self):
        fresh = [row("a.workers.dev"), row("b.workers.dev", uuid=UUID2)]
        snap = [row("a.workers.dev", status="dead", last_test=iso(0))]
        merged, stats = S.merge_snapshot(fresh, snap)
        self.assertEqual({r["server"] for r in merged},
                         {"a.workers.dev", "b.workers.dev"})
        self.assertEqual(stats["total"], 2)

    def test_snapshot_row_missing_from_fresh_is_appended(self):
        fresh = [row("a.workers.dev")]
        snap = [row("b.workers.dev", uuid=UUID2, status="dead",
                    last_test=iso(0))]
        merged, stats = S.merge_snapshot(fresh, snap)
        self.assertEqual(stats["appended"], 1)
        self.assertIn("b.workers.dev", {r["server"] for r in merged})

    def test_keys_match_case_insensitively(self):
        fresh = [row("A.Workers.dev", UUID.upper(), status="active",
                     last_test=iso(2))]
        snap = [row("a.workers.dev", UUID.lower(), status="dead",
                    last_test=iso(0))]
        merged, stats = S.merge_snapshot(fresh, snap)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["status"], "dead")

    def test_snapshot_without_timestamp_cannot_demote(self):
        fresh = [row("a.workers.dev", status="active", last_test=iso(0))]
        snap = [row("a.workers.dev", status="dead")]
        merged, _ = S.merge_snapshot(fresh, snap)
        self.assertEqual(merged[0]["status"], "active")

    def test_rows_without_uuid_are_ignored(self):
        merged, stats = S.merge_snapshot([row("a.workers.dev")],
                                         [{"server": "b.workers.dev"}])
        self.assertEqual(stats["total"], 1)


if __name__ == "__main__":
    unittest.main()
