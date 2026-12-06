#!/usr/bin/env python3
"""Tests for the edgetunnel -> PCB tunnel sidecar exporter.

Run with::

    python3 -m unittest discover -s scripts/tests -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import export_google_tunnel as E  # noqa: E402


def _row(**kw) -> dict:
    row = {
        "key": "1.2.3.4:443",
        "worker": "w1",
        "mode": "entry",
        "google_code": "200",
        "google_loc": "",
        "search": "200",
        "sorry": False,
        "ok": True,
    }
    row.update(kw)
    return row


class TestClassify(unittest.TestCase):
    def test_rules(self):
        self.assertEqual(E.classify(_row(
            google_code="302",
            google_loc="https://www.google.com.hk/url?pref=hkredirect&q=x",
        )), "send_cn")
        self.assertEqual(E.classify(_row(
            google_code="302", google_loc="https://www.google.cn/")),
            "send_cn")
        self.assertEqual(E.classify(_row(
            google_code="302", google_loc="https://www.google.com.hk/")),
            "hk")
        self.assertEqual(E.classify(_row(
            google_code="429", sorry=True,
            google_loc="https://www.google.com/sorry/index")), "captcha")
        self.assertEqual(E.classify(_row(
            google_code="200", search="429 https://www.google.com/search")),
            "captcha")
        self.assertEqual(E.classify(_row()), "clean")
        self.assertEqual(E.classify(_row(google_code="000")), "dead")
        self.assertEqual(E.classify(_row(google_code="ERR")), "dead")
        self.assertEqual(E.classify(_row(google_code=None)), "dead")


class TestCoverageGate(unittest.TestCase):
    def test_coverage_ok_requires_full_pool_by_default(self):
        self.assertTrue(E.coverage_ok({"coverage": 1.0}))
        self.assertFalse(E.coverage_ok({"coverage": 0.999}))
        self.assertFalse(E.coverage_ok({"coverage": None}))
        self.assertTrue(E.coverage_ok({"coverage": 0.5}, 0.5))

    def test_main_refuses_partial_and_does_not_write(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            results = d / "rows.jsonl"
            results.write_text(
                "\n".join(json.dumps(_row(key=f"10.0.0.{i}:443"))
                          for i in range(2)) + "\n",
                encoding="utf-8",
            )
            pool = d / "pool.txt"
            pool.write_text("".join(f"10.0.0.{i}:443\n" for i in range(4)),
                            encoding="utf-8")
            out = d / "tunnel.json"
            argv = [
                "export_google_tunnel.py",
                "--results", str(results),
                "--pool", str(pool),
                "--out", str(out),
            ]
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(E.main(), 3)
            self.assertFalse(out.exists())
            argv += ["--min-coverage", "0.5"]
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(E.main(), 0)
            self.assertTrue(out.exists())

    def test_main_ignores_outside_rows_when_measuring_coverage(self):
        """Rows for keys outside the pool must not inflate attempted."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            inside = [f"10.1.0.{i}:443" for i in range(2)]
            outside = [f"10.9.9.{i}:443" for i in range(10)]
            results = d / "rows.jsonl"
            results.write_text(
                "\n".join(json.dumps(_row(key=key))
                          for key in inside + outside) + "\n",
                encoding="utf-8",
            )
            pool = d / "pool.txt"
            pool.write_text("".join(f"10.1.0.{i}:443\n" for i in range(4)),
                            encoding="utf-8")
            out = d / "tunnel.json"
            argv = [
                "export_google_tunnel.py",
                "--results", str(results),
                "--pool", str(pool),
                "--out", str(out),
            ]
            with mock.patch.object(sys, "argv", argv):
                self.assertEqual(E.main(), 3)
            self.assertFalse(out.exists())


class TestBuildDoc(unittest.TestCase):
    def test_counts_and_strongest_verdict(self):
        rows = [
            _row(key="1.1.1.1:443", google_code="000", ok=False),
            # replay with a better verdict must win
            _row(key="1.1.1.1:443", google_code="302",
                 google_loc="https://www.google.com.hk/url?pref=hkredirect"),
            _row(key="2.2.2.2:443", google_code="302",
                 google_loc="https://www.google.com.hk/"),
            _row(key="3.3.3.3:443", google_code="200", loc="DE", colo="FRA"),
            _row(key="4.4.4.4:443", google_code="429", sorry=True),
            _row(key="5.5.5.5:443", google_code="000", mode="proxyip"),
        ]
        doc = E.build_doc(rows, now=1796500000, run_id="42", pool=10)
        self.assertEqual(doc["attempted"], 4)  # proxyip row filtered out
        self.assertEqual(doc["pool"], 10)
        self.assertEqual(doc["coverage"], 0.4)
        self.assertEqual(doc["verdicts"], {
            "send_cn": 1, "hk": 1, "captcha": 1, "clean": 1, "dead": 0,
        })
        self.assertEqual(doc["reachable"], 3)
        self.assertEqual(doc["send_cn"][0]["key"], "1.1.1.1:443")
        self.assertEqual(doc["send_cn"][0]["worker"], "w1")
        self.assertEqual(doc["send_cn"][0]["status"], "302")
        self.assertEqual(doc["by_worker"]["w1"]["send_cn"], 1)
        self.assertEqual(doc["ts_iso"], "2026-12-05T19:46:40Z")

    def test_bad_rows_are_skipped(self):
        rows = [{"key": ""}, {"no": "key"}, _row(), "bad"]
        doc = E.build_doc(rows, now=0, pool=0)
        self.assertEqual(doc["attempted"], 1)
        self.assertEqual(doc["pool"], 1)
        self.assertEqual(doc["coverage"], 1.0)

    def test_pool_membership_is_strict(self):
        rows = [
            _row(key="1.1.1.1:443"),
            _row(key="9.9.9.9:443", google_code="302",
                 google_loc="https://www.google.com.hk/url?pref=hkredirect"),
        ]
        doc = E.build_doc(rows, now=0, pool_keys={
            "1.1.1.1:443", "2.2.2.2:443",
        })
        self.assertEqual(doc["attempted"], 1)
        self.assertEqual(doc["pool"], 2)
        self.assertEqual(doc["coverage"], 0.5)
        self.assertEqual(sum(doc["verdicts"].values()), 1)
        self.assertEqual(doc["send_cn"], [])

    def test_read_rows_filters_mode_and_bad_json(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "a.jsonl"
            path.write_text(
                json.dumps(_row()) + "\n"
                + "not-json\n"
                + json.dumps(_row(mode="proxyip")) + "\n",
                encoding="utf-8",
            )
            rows = E.read_rows([str(path)], mode="entry")
            self.assertEqual(len(rows), 1)
            self.assertEqual(E.read_rows([str(path)], mode="")[0]["mode"],
                             "entry")


if __name__ == "__main__":
    unittest.main()
