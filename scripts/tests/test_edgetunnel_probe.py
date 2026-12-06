#!/usr/bin/env python3
"""Tests for the per-key safety wrapper in the edgetunnel probe."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import edgetunnel_cn_probe as P  # noqa: E402


class TestProbeOneSafe(unittest.TestCase):
    def test_bad_key_still_returns_a_row(self):
        rec = P.probe_one_safe(
            "/nonexistent/xray", "1.2.3.4:notaport", "entry", "yunlw", False)
        self.assertEqual(rec["key"], "1.2.3.4:notaport")
        self.assertEqual(rec["worker"], "yunlw")
        self.assertIn("ValueError", rec["error"])

    def test_every_pool_key_belongs_to_exactly_one_shard(self):
        keys = [f"10.0.0.{i}:443" for i in range(100)]
        for key in keys:
            hits = sum(P.shard_of(key, i, 10) for i in range(10))
            self.assertEqual(hits, 1, key)


if __name__ == "__main__":
    unittest.main()
