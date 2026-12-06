#!/usr/bin/env python3
"""Tests for edgetunnel candidate discovery and verification helpers."""
from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import discover_instances as D  # noqa: E402
import merge_instances as M  # noqa: E402
import verify_instances as V  # noqa: E402

UUID = "12345678-1234-1234-1234-123456789012"


def link(host: str, *, uuid: str = UUID, port: int = 443, **params) -> str:
    query = {"type": "ws", "security": "tls", "path": "/"}
    query.update(params)
    qs = "&".join(f"{k}={v}" for k, v in query.items())
    return f"vless://{uuid}@{host}:{port}?{qs}#node"


class TestParseLinks(unittest.TestCase):
    def test_workers_dev_ws_tls_accepted(self):
        rows = D.parse_links(link("a.b.workers.dev"), "test")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["server"], "a.b.workers.dev")
        self.assertEqual(rows[0]["port"], 443)

    def test_pages_dev_accepted(self):
        rows = D.parse_links(link("a.pages.dev", port=8443), "test")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["port"], 8443)

    def test_non_cf_host_rejected_by_default(self):
        self.assertEqual(D.parse_links(link("proxy.example.com"), "test"), [])

    def test_custom_frontend_needs_cf_sni_or_host(self):
        text = link("proxy.example.com", sni="edge.workers.dev")
        self.assertEqual(D.parse_links(text, "test"), [])
        rows = D.parse_links(text, "test", allow_custom_frontends=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["server"], "proxy.example.com")
        self.assertEqual(rows[0]["sni"], "edge.workers.dev")

    def test_custom_frontend_without_cf_hint_rejected(self):
        text = link("proxy.example.com", sni="proxy.example.com")
        self.assertEqual(
            D.parse_links(text, "test", allow_custom_frontends=True), [])

    def test_non_ws_or_plaintext_rejected(self):
        self.assertEqual(
            D.parse_links(link("a.workers.dev", type="grpc"), "test"), [])
        self.assertEqual(
            D.parse_links(link("a.workers.dev", security="none"), "test"), [])

    def test_short_uuid_rejected(self):
        self.assertEqual(
            D.parse_links(link("a.workers.dev", uuid="short"), "test"), [])

    def test_ed_query_is_folded_into_path(self):
        rows = D.parse_links(
            link("a.workers.dev", path="/ws", ed="2560"), "test")
        self.assertIn("ed=2560", rows[0]["path"])

    def test_uuid_is_normalized_to_lower_case(self):
        rows = D.parse_links(link("a.workers.dev", uuid=UUID.upper()), "test")
        self.assertEqual(rows[0]["uuid"], UUID)

    def test_unbracketed_ipv6_port_does_not_abort(self):
        text = (f"vless://{UUID}@0000:0000:0000:0000:ffff:c238:9484:443"
                "?type=ws&security=tls#node")
        self.assertEqual(D.parse_links(text, "test"), [])


class TestPortCollapse(unittest.TestCase):
    def test_prefers_443_per_worker(self):
        rows = [
            {"server": "a.workers.dev", "uuid": UUID, "port": 8443},
            {"server": "a.workers.dev", "uuid": UUID, "port": 443},
            {"server": "a.workers.dev", "uuid": UUID, "port": 2053},
        ]
        picked = D.one_per_worker(rows)
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0]["port"], 443)

    def test_keeps_same_uuid_on_different_servers(self):
        rows = [
            {"server": "a.workers.dev", "uuid": UUID, "port": 443},
            {"server": "b.workers.dev", "uuid": UUID, "port": 443},
        ]
        self.assertEqual(len(D.one_per_worker(rows)), 2)

    def test_unknown_port_sorts_last(self):
        rows = [
            {"server": "a.workers.dev", "uuid": UUID, "port": 9999},
            {"server": "a.workers.dev", "uuid": UUID, "port": 2053},
        ]
        self.assertEqual(D.one_per_worker(rows)[0]["port"], 2053)

    def test_front_ip_variants_of_one_worker_collapse(self):
        # entry mode dials the pool key, so only host/sni/uuid/path matter.
        rows = [
            {"server": "1.2.3.4", "port": 443, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/sub"},
            {"server": "5.6.7.8", "port": 2053, "uuid": UUID,
             "host": "Edge.Workers.dev", "sni": "edge.workers.dev",
             "path": "/sub"},
        ]
        picked = D.one_per_worker(rows)
        self.assertEqual(len(picked), 1)

    def test_mixed_case_cf_suffix_is_one_worker(self):
        # Public subscriptions publish ``.Workers.Dev`` / ``.PAGES.dev``.
        rows = [
            {"server": "104.16.0.1", "port": 443, "uuid": UUID,
             "host": "Edge.Workers.Dev", "sni": "Edge.Workers.Dev",
             "path": "/"},
            {"server": "104.16.0.2", "port": 2053, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/"},
        ]
        self.assertEqual(len(D.one_per_worker(rows)), 1)

    def test_direct_worker_name_wins_over_front_ip(self):
        rows = [
            {"server": "1.2.3.4", "port": 443, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/sub"},
            {"server": "edge.workers.dev", "port": 8443, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/sub"},
        ]
        picked = D.one_per_worker(rows)
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0]["server"], "edge.workers.dev")
        self.assertEqual(picked[0]["port"], 8443)

    def test_distinct_paths_are_kept_for_one_worker(self):
        rows = [
            {"server": "1.2.3.4", "port": 443, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/a"},
            {"server": "1.2.3.4", "port": 443, "uuid": UUID,
             "host": "edge.workers.dev", "sni": "edge.workers.dev",
             "path": "/b"},
        ]
        self.assertEqual(len(D.one_per_worker(rows)), 2)


class TestCandidateId(unittest.TestCase):
    def _row(self, path):
        return {"server": "edge.workers.dev", "port": 443, "uuid": UUID,
                "path": path}

    def test_path_variants_get_distinct_ids(self):
        # ``one_per_worker`` keeps one probe per path, so the ids must not
        # collapse them into one shard identity.
        self.assertNotEqual(D.candidate_id(self._row("/a")),
                            D.candidate_id(self._row("/b")))

    def test_missing_path_equals_root(self):
        self.assertEqual(D.candidate_id(self._row("")),
                         D.candidate_id(self._row("/")))

    def test_same_request_keeps_the_same_id(self):
        self.assertEqual(D.candidate_id(self._row("/a")),
                         D.candidate_id(self._row("/a")))

    def test_identity_uses_worker_name_not_front_ip(self):
        row = {"server": "1.2.3.4", "port": 443, "uuid": UUID,
               "host": "Edge.Workers.dev", "sni": "1.2.3.4"}
        self.assertIn(("edge.workers.dev", UUID), D.identity_keys(row))


class TestPathScore(unittest.TestCase):
    def test_vless_subscription_scores_above_readme(self):
        self.assertGreater(D.path_score("subs/vless_001.txt"),
                           D.path_score("README.md"))

    def test_tree_candidate_filter_keeps_subscriptions(self):
        self.assertGreaterEqual(D.path_score("output/all.txt"), 20)
        self.assertLess(D.path_score("docs/example.md"), 20)


class TestSelectFiles(unittest.TestCase):
    def test_both_sources_keep_a_budget(self):
        code = [("r", f"code{i}.txt") for i in range(10)]
        tree = [("r", f"tree{i}.txt") for i in range(10)]
        picked = D.select_files(code, tree, 3, 4)
        self.assertEqual(len(picked), 7)
        self.assertEqual(picked[:3], code[:3])
        self.assertEqual(picked[3:], tree[:4])

    def test_duplicates_are_removed_within_each_source(self):
        code = [("r", "a.txt"), ("r", "a.txt")]
        tree = [("r", "b.txt"), ("r", "b.txt")]
        self.assertEqual(D.select_files(code, tree, 5, 5),
                         [("r", "a.txt"), ("r", "b.txt")])


class TestInterleave(unittest.TestCase):
    def test_each_query_gets_a_first_slot_before_any_second(self):
        a = [("r", "a1", ""), ("r", "a2", "")]
        b = [("r", "b1", "")]
        self.assertEqual(D.interleave([a, b]),
                         [a[0], b[0], a[1]])

    def test_empty_batches_are_ignored(self):
        a = [("r", "a1", "")]
        self.assertEqual(D.interleave([a, [], a]), [a[0], a[0]])
        self.assertEqual(D.interleave([]), [])


class TestEmptyQueries(unittest.TestCase):
    def test_only_zero_yield_queries_are_retried(self):
        counts = {"a": 100, "b": 0, "c": 0}
        self.assertEqual(D.empty_queries(counts, ["a", "b", "c", "d"]),
                         ["b", "c"])

    def test_nothing_to_retry_when_all_queries_yielded(self):
        self.assertEqual(D.empty_queries({"a": 10}, ["a"]), [])


class TestRepoTree(unittest.TestCase):
    def test_readme_is_kept_alongside_high_score_files(self):
        tree = "\n".join(["README.md", "subs/vless_001.txt",
                          "docs/example.md", "output/all.txt"])
        old = D.gh
        D.gh = lambda *a, **k: tree
        try:
            rows = D.repo_tree_files("owner/repo", 2)
        finally:
            D.gh = old
        paths = [p for _, p in rows]
        self.assertIn("README.md", paths)
        self.assertIn("subs/vless_001.txt", paths)
        self.assertNotIn("docs/example.md", paths)


class TestMergeKey(unittest.TestCase):
    def test_identity_is_case_insensitive(self):
        a = {"server": "A.Workers.dev", "port": "443", "uuid": UUID.upper()}
        b = {"server": "a.workers.dev", "port": 443, "uuid": UUID}
        self.assertEqual(M.key_of(a), M.key_of(b))


class TestVerifyKeys(unittest.TestCase):
    def _pool(self) -> str:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        for i in range(10):
            tmp.write(f"10.0.0.{i}:443\n")
        tmp.close()
        return tmp.name

    def test_keys_are_distinct_and_from_pool(self):
        path = self._pool()
        try:
            keys = V.load_keys(path, 3, 0)
            self.assertEqual(len(keys), 3)
            self.assertEqual(len(set(keys)), 3)
            self.assertTrue(all(k.startswith("10.0.0.") for k in keys))
        finally:
            Path(path).unlink()

    def test_shard_salt_changes_selection(self):
        path = self._pool()
        try:
            self.assertNotEqual(V.load_keys(path, 3, 0),
                                V.load_keys(path, 3, 1))
        finally:
            Path(path).unlink()

    def test_try_survives_a_probe_exception(self):
        calls = []

        def boom(c, key):
            calls.append(key)
            raise RuntimeError("xray crashed")

        old = V.probe
        V.probe = boom
        try:
            c = {"name": "n", "server": "a.workers.dev", "port": 443,
                 "uuid": UUID, "path": "/", "sni": "a.workers.dev",
                 "host": "a.workers.dev"}
            got, rec, err = V._try(c, ["k1", "k2"])
            self.assertIs(got, c)
            self.assertIsNone(rec)
            self.assertIn("RuntimeError", err)
            self.assertEqual(calls, ["k1", "k2"])
        finally:
            V.probe = old

    def test_try_returns_first_working_key(self):
        def ok(c, key):
            return {"g": "200" if key == "good" else "000"}

        old = V.probe
        V.probe = ok
        try:
            c = {"name": "n", "server": "a.workers.dev", "port": 443,
                 "uuid": UUID, "path": "/", "sni": "a.workers.dev",
                 "host": "a.workers.dev"}
            _, rec, err = V._try(c, ["bad", "good"])
            self.assertEqual(rec["g"], "200")
            self.assertEqual(err, "")
        finally:
            V.probe = old


def iso_days_ago(days: int) -> str:
    ts = datetime.now(timezone.utc) - timedelta(days=days)
    return ts.strftime("%Y-%m-%dT%H:%M:%SZ")


class TestExpectedPages(unittest.TestCase):
    def test_zero_results_means_one_page(self):
        self.assertEqual(D.expected_pages(0, 5), 1)

    def test_partial_page_is_the_last(self):
        self.assertEqual(D.expected_pages(55, 5), 1)
        self.assertEqual(D.expected_pages(100, 5), 1)

    def test_a_second_page_is_expected_above_one_hundred(self):
        self.assertEqual(D.expected_pages(101, 5), 2)

    def test_caller_page_cap_wins(self):
        self.assertEqual(D.expected_pages(1006, 5), 5)

    def test_github_serves_at_most_ten_pages(self):
        self.assertEqual(D.expected_pages(5000, 20), 10)


class TestSearchParsing(unittest.TestCase):
    def test_code_search_parses_repo_path_and_push_date(self):
        out = ("owner/repo\tsubs/a.txt\t2026-12-01T00:00:00Z\n"
               "owner/repo\tsubs/b.txt\t2026-11-01T00:00:00Z\n")
        with patch.object(D, "gh", return_value=out):
            rows = D.code_search("q", 1).items
        self.assertEqual(rows[0], ("owner/repo", "subs/a.txt",
                                   "2026-12-01T00:00:00Z"))
        self.assertEqual(len(rows), 2)

    def test_code_search_survives_a_missing_push_date(self):
        with patch.object(D, "gh", return_value="owner/repo\tsubs/a.txt\n"):
            rows = D.code_search("q", 1).items
        self.assertEqual(rows, [("owner/repo", "subs/a.txt", "")])

    def test_repo_search_parses_name_and_push_date(self):
        with patch.object(D, "gh",
                          return_value="a/b\t2026-12-01T00:00:00Z\nc/d\t\n"):
            rows = D.repo_search("q", 10)
        self.assertEqual(rows, [("a/b", "2026-12-01T00:00:00Z"),
                                ("c/d", "")])

    def test_empty_search_page_is_retried(self):
        out = "owner/repo\tsubs/a.txt\t2026-12-01T00:00:00Z\n"
        with patch.object(D, "gh", side_effect=["", out]), \
             patch.object(D.time, "sleep"):
            rows = D.code_search("q", 1).items
        self.assertEqual(len(rows), 1)

    def test_three_empty_pages_mean_zero(self):
        with patch.object(D, "gh", return_value="") as m, \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 1)
        self.assertEqual(res.items, [])
        self.assertEqual(res.missed, [1])
        self.assertEqual(m.call_count, 3)

    def test_total_count_stops_paging_after_one_page(self):
        out = "#total\t100\n" + "\n".join(f"o/r\tp{i}.txt\t"
                                          for i in range(100))
        with patch.object(D, "gh", return_value=out) as m, \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 5)
        self.assertEqual(len(res.items), 100)
        self.assertEqual(res.total, 100)
        self.assertEqual(m.call_count, 1)

    def test_total_count_keeps_paging_to_the_last_page(self):
        p1 = "#total\t150\n" + "\n".join(f"o/r\tp{i}.txt\t"
                                         for i in range(100))
        p2 = "#total\t150\n" + "\n".join(f"o/r\tq{i}.txt\t"
                                         for i in range(50))
        with patch.object(D, "gh", side_effect=[p1, p2]) as m, \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 5)
        self.assertEqual(len(res.items), 150)
        self.assertEqual(res.missed, [])
        self.assertEqual(m.call_count, 2)

    def test_a_lower_total_on_one_page_does_not_stop_paging(self):
        rows = "\n".join(f"o/r\tp{i}.txt\t" for i in range(100))
        with patch.object(D, "gh",
                          side_effect=[f"#total\t300\n{rows}",
                                       f"#total\t150\n{rows}",
                                       f"#total\t300\n{rows}"]) as m, \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 5)
        self.assertEqual(len(res.items), 300)
        self.assertEqual(res.total, 300)
        self.assertEqual(m.call_count, 3)

    def test_transient_middle_page_is_returned_as_missed(self):
        rows = "\n".join(f"o/r\tp{i}.txt\t" for i in range(100))
        p1 = f"#total\t300\n{rows}"
        p3 = f"#total\t300\n{rows}"
        with patch.object(D, "gh",
                          side_effect=[p1, "", "", "", p3]) as m, \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 5)
        self.assertEqual(len(res.items), 200)
        self.assertEqual(res.missed, [2])
        self.assertEqual(m.call_count, 5)

    def test_expired_deadline_skips_retries(self):
        with patch.object(D, "gh", return_value="") as m, \
             patch.object(D.time, "monotonic", return_value=2000), \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 1, deadline=1000)
        self.assertEqual(res.items, [])
        self.assertEqual(m.call_count, 1)

    def test_deadline_stops_before_the_second_page(self):
        out = "\n".join(f"o/r\tp{i}.txt\t" for i in range(100))
        with patch.object(D, "gh", return_value=out) as m, \
             patch.object(D.time, "monotonic", return_value=2000), \
             patch.object(D.time, "sleep"):
            res = D.code_search("q", 5, deadline=1000)
        self.assertEqual(len(res.items), 100)
        self.assertEqual(m.call_count, 1)


class TestSeenKeys(unittest.TestCase):
    def _entry(self, last_test):
        return {"server": "a.workers.dev", "host": "a.workers.dev",
                "sni": "a.workers.dev", "uuid": UUID, "last_test": last_test}

    def test_iso_last_test_is_honoured(self):
        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc).timestamp()
        skip = D.seen_keys({"k": self._entry("2026-12-05T12:00:00Z")}, 14, now)
        self.assertIn(("a.workers.dev", UUID), skip)

    def test_stale_iso_last_test_is_ignored(self):
        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc).timestamp()
        skip = D.seen_keys({"k": self._entry("2026-11-01T00:00:00Z")}, 14, now)
        self.assertEqual(skip, set())

    def test_numeric_epoch_is_still_supported(self):
        now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc).timestamp()
        skip = D.seen_keys({"k": self._entry(now - 3600)}, 14, now)
        self.assertIn(("a.workers.dev", UUID), skip)


class TestPushDates(unittest.TestCase):
    def test_fills_missing_dates_from_repo_api(self):
        files = [("a/b", "x.txt", ""), ("a/b", "y.txt", ""),
                 ("c/d", "z.txt", "2026-01-01T00:00:00Z")]

        def fake(repo_args, *a, **kw):
            self.assertIn("repos/a/b", repo_args)
            return "2026-12-01T00:00:00Z\n"

        with patch.object(D, "gh", side_effect=fake):
            out = D.fill_push_dates(files, cap=10)
        self.assertEqual([row[2] for row in out],
                         ["2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z",
                          "2026-01-01T00:00:00Z"])

    def test_existing_dates_need_no_api_call(self):
        files = [("c/d", "z.txt", "2026-01-01T00:00:00Z")]
        with patch.object(D, "gh") as m:
            out = D.fill_push_dates(files, cap=10)
        m.assert_not_called()
        self.assertEqual(out, files)

    def test_cap_bounds_metadata_requests(self):
        files = [(f"a/{i}", "x.txt", "") for i in range(5)]
        with patch.object(D, "gh", return_value="") as m:
            D.fill_push_dates(files, cap=2)
        self.assertEqual(m.call_count, 2)


class TestCandidateScore(unittest.TestCase):
    def _row(self, **kw):
        row = {"server": "1.2.3.4", "port": 443, "uuid": UUID, "path": "/",
               "host": "a.workers.dev", "sni": "a.workers.dev",
               "src": "test", "occurrences": 1, "source_count": 1,
               "repo_pushed_at": ""}
        row.update(kw)
        return row

    def test_direct_worker_beats_front_ip(self):
        direct = self._row(server="a.workers.dev")
        front = self._row()
        self.assertGreater(D.candidate_score(direct), D.candidate_score(front))

    def test_recent_repo_beats_stale_repo(self):
        fresh = self._row(repo_pushed_at=iso_days_ago(5))
        stale = self._row(repo_pushed_at=iso_days_ago(800))
        self.assertGreater(D.candidate_score(fresh), D.candidate_score(stale))

    def test_repeated_and_cross_source_links_score_higher(self):
        plain = self._row()
        repeated = self._row(occurrences=6, source_count=3)
        self.assertGreater(D.candidate_score(repeated),
                           D.candidate_score(plain))

    def test_edgetunnel_path_hint_scores_higher(self):
        plain = self._row()
        hinted = self._row(path="/?ed=2560")
        self.assertGreater(D.candidate_score(hinted), D.candidate_score(plain))


class TestSelectCandidates(unittest.TestCase):
    def _row(self, src, score_path):
        return {"server": "a.workers.dev", "port": 443, "uuid": UUID,
                "path": score_path, "host": "a.workers.dev",
                "sni": "a.workers.dev", "src": src, "occurrences": 1,
                "source_count": 1, "repo_pushed_at": ""}

    def test_per_source_cap_keeps_sources_diverse(self):
        rows = [self._row("a", f"/a{i}") for i in range(5)]
        rows += [self._row("b", "/b0")]
        picked = D.select_candidates(rows, max_total=3, max_per_source=2)
        self.assertEqual(len(picked), 3)
        self.assertEqual(sum(1 for c in picked if c["src"] == "a"), 2)
        self.assertEqual(sum(1 for c in picked if c["src"] == "b"), 1)

    def test_total_cap_zero_means_unlimited(self):
        rows = [self._row("a", f"/a{i}") for i in range(3)]
        self.assertEqual(len(D.select_candidates(rows, 0, 0)), 3)

    def test_ranked_order_is_deterministic(self):
        rows = [self._row("a", "/z"), self._row("a", "/a")]
        picked = D.select_candidates(rows, 0, 0)
        self.assertEqual([c["path"] for c in picked], ["/a", "/z"])


class TestMergeHelpers(unittest.TestCase):
    def test_iso_and_numeric_timestamps_are_accepted(self):
        now = datetime.now(timezone.utc).timestamp()
        iso = datetime.fromtimestamp(now, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        self.assertAlmostEqual(M.parse_seen_time(iso), int(now), delta=1)
        self.assertEqual(M.parse_seen_time(now), now)
        self.assertEqual(M.parse_seen_time("not a date"), 0.0)

    def test_fractional_and_offset_iso_timestamps_are_accepted(self):
        expected = datetime(2026, 12, 6, 13, 35, 0, 123000,
                            tzinfo=timezone.utc).timestamp()
        for value in ("2026-12-06T13:35:00.123Z",
                      "2026-12-06T13:35:00.123+00:00"):
            self.assertAlmostEqual(M.parse_seen_time(value), expected,
                                   places=3)

    def test_worker_host_prefers_sni_then_host_then_server(self):
        self.assertEqual(M.worker_host({
            "sni": "A.workers.dev", "host": "b.pages.dev",
            "server": "1.2.3.4"}), "a.workers.dev")
        self.assertEqual(M.worker_host({
            "host": "B.pages.dev", "server": "1.2.3.4"}), "b.pages.dev")
        self.assertEqual(M.worker_host({"server": "1.2.3.4"}), "1.2.3.4")


class TestMergeSeen(unittest.TestCase):
    def _run(self, td: str, verified: dict, seen: dict, *extra: str,
             instances: list | None = None):
        root = Path(td)
        (root / "verified-0.json").write_text(json.dumps(verified))
        (root / "instances.json").write_text(
            json.dumps({"instances": instances or []}))
        (root / "seen.json").write_text(json.dumps({"seen": seen}))
        cmd = [sys.executable, str(Path(M.__file__)),
               "--verified", str(root / "verified-*.json"),
               "--instances", str(root / "instances.json"),
               "--seen", str(root / "seen.json"),
               "--out-instances", str(root / "out-instances.json"),
               "--out-validated", str(root / "out-validated.json"),
               "--out-seen", str(root / "out-seen.json"), *extra]
        return subprocess.run(cmd, check=True, capture_output=True, text=True)

    @staticmethod
    def _iso(days: float) -> str:
        ts = datetime.now(timezone.utc) - timedelta(days=days)
        return ts.strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_dead_candidate_keeps_endpoint_for_next_run(self):
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {
                "ok": [],
                "dead": [{"id": "x", "server": "104.16.0.1", "port": 443,
                          "uuid": UUID, "name": "n", "path": "/sub",
                          "sni": "a.workers.dev", "host": "a.workers.dev"}],
            }, {})
            seen = json.loads(
                (Path(td) / "out-seen.json").read_text())["seen"]
            entry = next(iter(seen.values()))
            self.assertEqual(entry["host"], "a.workers.dev")
            self.assertEqual(entry["sni"], "a.workers.dev")

    def test_stale_iso_and_numeric_timestamps_are_pruned(self):
        now = datetime.now(timezone.utc).timestamp()
        seen = {
            "recent-iso": {"last_test": self._iso(1)},
            "stale-iso": {"last_test": self._iso(20)},
            "recent-epoch": {"last_test": now - 3600},
            "stale-epoch": {"last_test": now - 20 * 86400},
        }
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {"ok": [], "dead": []}, seen)
            kept = json.loads(
                (Path(td) / "out-seen.json").read_text())["seen"]
        self.assertEqual(set(kept), {"recent-iso", "recent-epoch"})

    def test_seen_cap_keeps_the_newest(self):
        seen = {
            "three-days": {"last_test": self._iso(3)},
            "two-days": {"last_test": self._iso(2)},
            "one-day": {"last_test": self._iso(1)},
        }
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {"ok": [], "dead": []}, seen, "--seen-cap", "2")
            kept = json.loads(
                (Path(td) / "out-seen.json").read_text())["seen"]
        self.assertEqual(set(kept), {"one-day", "two-days"})

    def test_seen_cap_sorts_mixed_iso_and_epoch(self):
        now = datetime.now(timezone.utc).timestamp()
        seen = {
            "old-iso": {"last_test": self._iso(3)},
            "new-epoch": {"last_test": now - 3600},
        }
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {"ok": [], "dead": []}, seen, "--seen-cap", "1")
            kept = json.loads(
                (Path(td) / "out-seen.json").read_text())["seen"]
        self.assertEqual(set(kept), {"new-epoch"})

    def test_seen_cap_sorts_epoch_against_iso(self):
        now = datetime.now(timezone.utc).timestamp()
        seen = {
            "old-epoch": {"last_test": now - 3 * 86400},
            "new-iso": {"last_test": self._iso(1)},
        }
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {"ok": [], "dead": []}, seen, "--seen-cap", "1")
            kept = json.loads(
                (Path(td) / "out-seen.json").read_text())["seen"]
        self.assertEqual(set(kept), {"new-iso"})

    def test_distinct_worker_count_uses_host_not_front_ip(self):
        row = {"port": 443, "uuid": UUID, "path": "/", "name": "n",
               "sni": "a.workers.dev", "host": "a.workers.dev"}
        with tempfile.TemporaryDirectory() as td:
            proc = self._run(td, {
                "ok": [dict(row, server="104.16.0.1"),
                       dict(row, server="104.16.0.2")],
                "dead": [],
            }, {})
        self.assertIn("active 2 nodes / 1 distinct workers", proc.stdout)

    def test_retry_recomputes_from_fresh_state(self):
        # A concurrent run may push between our merge and push.  The retry
        # re-runs the merge against that fresh state, so both runs' rows stay.
        a = {"server": "a.workers.dev", "port": 443, "uuid": UUID,
             "name": "a", "path": "/"}
        b = {"server": "b.workers.dev", "port": 443,
             "uuid": "87654321-4321-4321-4321-210987654321",
             "name": "b", "path": "/"}
        with tempfile.TemporaryDirectory() as td:
            self._run(td, {"ok": [a], "dead": []}, {})
            first = json.loads(
                (Path(td) / "out-instances.json").read_text())["instances"]
            self._run(td, {"ok": [b], "dead": []}, {}, instances=first)
            merged = json.loads(
                (Path(td) / "out-instances.json").read_text())["instances"]
        self.assertEqual({x["name"] for x in merged}, {"a", "b"})


class TestDeadRecord(unittest.TestCase):
    def test_dead_row_keeps_worker_identity(self):
        c = {"id": "x", "server": "104.16.0.1", "port": 443, "uuid": UUID,
             "name": "n", "path": "/sub", "sni": "a.workers.dev",
             "host": "a.workers.dev", "src": "test"}
        rec = V.dead_record(c)
        self.assertEqual(rec["host"], "a.workers.dev")
        self.assertEqual(rec["sni"], "a.workers.dev")
        self.assertEqual(rec["path"], "/sub")
        self.assertEqual(rec["src"], "test")

    def test_dead_row_ignores_unknown_fields(self):
        rec = V.dead_record({"server": "a.workers.dev", "uuid": UUID,
                             "junk": "drop me"})
        self.assertNotIn("junk", rec)


class TestDiscoverMainRecovery(unittest.TestCase):
    def test_missed_page_is_retried_in_the_second_pass(self):
        query = '"workers.dev" "vless" "ws"'
        first = "\n".join(f"o/r\tf{i}.txt\t2026-12-01T00:00:00Z"
                          for i in range(100))
        second = "\n".join(f"o/r\tg{i}.txt\t2026-12-01T00:00:00Z"
                           for i in range(50))
        page_calls = {1: 0, 2: 0}

        def fake_gh(argv):
            if "search/code" not in argv:
                return ""
            page = int(next(a for a in argv
                            if a.startswith("page=")).split("=", 1)[1])
            page_calls[page] += 1
            if page == 1:
                return f"#total\t150\n{first}"
            if page_calls[page] <= 3:
                return ""
            return f"#total\t150\n{second}"

        link = (f"vless://{UUID}@a.workers.dev:443"
                "?type=ws&security=tls&path=%2F&sni=a.workers.dev")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "instances.json").write_text('{"instances": []}')
            (root / "seen.json").write_text('{"seen": {}}')
            argv = [
                "discover", "--out", str(root / "out.json"),
                "--instances", str(root / "instances.json"),
                "--seen", str(root / "seen.json"),
                "--pages", "2", "--repos", "0", "--files-per-repo", "1",
                "--max-code-files", "200", "--max-tree-files", "0",
                "--max-candidates", "10", "--max-per-source", "10",
                "--code-budget", "60", "--retry-pages", "1",
                "--workers", "2",
            ]
            buf = io.StringIO()
            with patch.object(D, "CODE_QUERIES", [query]), \
                 patch.object(D, "gh", side_effect=fake_gh), \
                 patch.object(D, "fetch", return_value=link), \
                 patch.object(D, "repo_search", return_value=[]), \
                 patch.object(D.time, "sleep"), \
                 patch.object(sys, "argv", argv), \
                 redirect_stdout(buf):
                rc = D.main()
        self.assertEqual(rc, 0)
        output = buf.getvalue()
        self.assertIn("missed pages [2]", output)
        self.assertIn("page 2 second pass: 50 files", output)

    def test_page_retry_precedes_empty_query_reruns(self):
        # Run 47666023108 spent 801s of the 900s second pass on eleven
        # empty-query re-runs, leaving only 150s for known-missing pages:
        # three of twelve were retried.  A page inside ``total_count`` is a
        # near-certain recovery, so it must be attempted before a speculative
        # query re-run can consume the window.
        queries = ["q1", "q2"]
        clock = {"t": 1000.0}
        search_calls = {"q1": 0}

        def fake_monotonic():
            return clock["t"]

        def fake_sleep(seconds):
            clock["t"] += seconds

        def fake_code_search(q, pages, deadline=None):
            search_calls[q] = search_calls.get(q, 0) + 1
            clock["t"] += 20
            if q == "q1" and search_calls[q] == 1:
                return D.CodeSearch(items=[], total=0, missed=[1])
            if q == "q1":
                # The re-run would eat the rest of the window.
                clock["t"] += 500
                return D.CodeSearch(
                    items=[("o/r", "q1.txt", "")], total=1, missed=[])
            return D.CodeSearch(
                items=[("o/r", "q2.txt", "")], total=150, missed=[2])

        page_calls = []

        def fake_code_page(q, page, deadline=None):
            page_calls.append((q, page))
            clock["t"] += 10
            return [("o/r", "recovered.txt", "")], 150

        link = (f"vless://{UUID}@a.workers.dev:443"
                "?type=ws&security=tls&path=%2F&sni=a.workers.dev")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "instances.json").write_text('{"instances": []}')
            (root / "seen.json").write_text('{"seen": {}}')
            argv = [
                "discover", "--out", str(root / "out.json"),
                "--instances", str(root / "instances.json"),
                "--seen", str(root / "seen.json"),
                "--pages", "2", "--repos", "0", "--files-per-repo", "1",
                "--max-code-files", "10", "--max-tree-files", "0",
                "--max-candidates", "10", "--max-per-source", "10",
                "--code-budget", "300", "--retry-pages", "1",
                "--workers", "2",
            ]
            buf = io.StringIO()
            with patch.object(D, "CODE_QUERIES", queries), \
                 patch.object(D, "code_search", side_effect=fake_code_search), \
                 patch.object(D, "code_page", side_effect=fake_code_page), \
                 patch.object(D.time, "monotonic", side_effect=fake_monotonic), \
                 patch.object(D.time, "sleep", side_effect=fake_sleep), \
                 patch.object(D, "fetch", return_value=link), \
                 patch.object(D, "repo_search", return_value=[]), \
                 patch.object(sys, "argv", argv), \
                 redirect_stdout(buf):
                rc = D.main()
        self.assertEqual(rc, 0)
        output = buf.getvalue()
        self.assertIn(("q2", 2), page_calls)
        self.assertIn("page 2 second pass: 1 files", output)
        self.assertIn("'q1' second pass: 1 files", output)
        self.assertLess(output.index("page 2 second pass"),
                        output.index("'q1' second pass"))

    def test_page_retry_keeps_recovered_pages_when_budget_ends(self):
        # The page budget can run out between two pages of the same query.
        # Pages already recovered must still reach ``code_batches`` instead of
        # being dropped with the early return.
        query = '"workers.dev" "vless" "ws"'
        first = [("o/r", f"f{i}.txt", "") for i in range(100)]
        recovered = ("o/r", "recovered.txt", "")
        captured = {}

        def fake_code_search(q, pages, deadline=None):
            return D.CodeSearch(items=first, total=300, missed=[2, 3])

        def fake_code_page(q, page, deadline=None):
            self.assertEqual(page, 2)
            return [recovered], 300

        real_interleave = D.interleave

        def spy_interleave(batches):
            captured["batches"] = [list(b) for b in batches]
            return real_interleave(batches)

        link = (f"vless://{UUID}@a.workers.dev:443"
                "?type=ws&security=tls&path=%2F&sni=a.workers.dev")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "instances.json").write_text('{"instances": []}')
            (root / "seen.json").write_text('{"seen": {}}')
            argv = [
                "discover", "--out", str(root / "out.json"),
                "--instances", str(root / "instances.json"),
                "--seen", str(root / "seen.json"),
                "--pages", "3", "--repos", "0", "--files-per-repo", "1",
                "--max-code-files", "10", "--max-tree-files", "0",
                "--max-candidates", "10", "--max-per-source", "10",
                "--code-budget", "60", "--retry-pages", "1",
                "--workers", "2",
            ]
            buf = io.StringIO()
            with patch.object(D, "CODE_QUERIES", [query]), \
                 patch.object(D, "code_search", side_effect=fake_code_search), \
                 patch.object(D, "code_page", side_effect=fake_code_page), \
                 patch.object(D, "interleave", side_effect=spy_interleave), \
                 patch.object(D.time, "sleep"), \
                 patch.object(D, "fetch", return_value=link), \
                 patch.object(D, "repo_search", return_value=[]), \
                 patch.object(sys, "argv", argv), \
                 redirect_stdout(buf):
                rc = D.main()
        self.assertEqual(rc, 0)
        output = buf.getvalue()
        self.assertIn("page 2 second pass: 1 files", output)
        self.assertNotIn("page 3 second pass", output)
        self.assertIn(recovered, [row for batch in captured["batches"]
                                  for row in batch])

    def test_second_pass_keeps_going_after_480s(self):
        # Run 47660009229 stopped the re-run pass after 480s even though the
        # 1800s code budget still had room, so later empty queries were never
        # retried.  The window is now 900s; both re-runs must happen.
        queries = ["q1", "q2"]
        clock = {"t": 1000.0}
        calls: dict[str, int] = {}

        def fake_monotonic():
            return clock["t"]

        def fake_sleep(seconds):
            clock["t"] += seconds

        def fake_code_search(q, pages, deadline=None):
            calls[q] = calls.get(q, 0) + 1
            clock["t"] += 500
            if calls[q] == 1:
                return D.CodeSearch(items=[], total=0, missed=[1])
            return D.CodeSearch(
                items=[("o/r", f"{q}.txt", "")], total=1, missed=[])

        link = (f"vless://{UUID}@a.workers.dev:443"
                "?type=ws&security=tls&path=%2F&sni=a.workers.dev")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "instances.json").write_text('{"instances": []}')
            (root / "seen.json").write_text('{"seen": {}}')
            argv = [
                "discover", "--out", str(root / "out.json"),
                "--instances", str(root / "instances.json"),
                "--seen", str(root / "seen.json"),
                "--pages", "1", "--repos", "0", "--files-per-repo", "1",
                "--max-code-files", "10", "--max-tree-files", "0",
                "--max-candidates", "10", "--max-per-source", "10",
                "--code-budget", "1800", "--retry-pages", "0",
                "--workers", "2",
            ]
            buf = io.StringIO()
            with patch.object(D, "CODE_QUERIES", queries), \
                 patch.object(D, "code_search", side_effect=fake_code_search), \
                 patch.object(D.time, "monotonic", side_effect=fake_monotonic), \
                 patch.object(D.time, "sleep", side_effect=fake_sleep), \
                 patch.object(D, "fetch", return_value=link), \
                 patch.object(D, "repo_search", return_value=[]), \
                 patch.object(sys, "argv", argv), \
                 redirect_stdout(buf):
                rc = D.main()
        self.assertEqual(rc, 0)
        output = buf.getvalue()
        self.assertIn("second pass: 2 empty queries", output)
        self.assertIn("'q1' second pass: 1 files", output)
        self.assertIn("'q2' second pass: 1 files", output)
        self.assertNotIn("budget exhausted in second pass", output)

    def test_missed_page_from_the_query_rerun_is_retried_too(self):
        query = '"workers.dev" "vless" "ws"'
        first = "\n".join(f"o/r\tf{i}.txt\t2026-12-01T00:00:00Z"
                          for i in range(100))
        second = "\n".join(f"o/r\tg{i}.txt\t2026-12-01T00:00:00Z"
                           for i in range(50))
        calls = {1: 0, 2: 0}

        def fake_gh(argv):
            if "search/code" not in argv:
                return ""
            page = int(next(a for a in argv
                            if a.startswith("page=")).split("=", 1)[1])
            calls[page] += 1
            if page == 1:
                # Three failed attempts in pass one; recover on the re-run.
                if calls[1] <= 3:
                    return ""
                return f"#total\t150\n{first}"
            # Empty during the query re-run, then recovered by the page pass.
            if calls[2] <= 3:
                return ""
            return f"#total\t150\n{second}"

        link = (f"vless://{UUID}@a.workers.dev:443"
                "?type=ws&security=tls&path=%2F&sni=a.workers.dev")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "instances.json").write_text('{"instances": []}')
            (root / "seen.json").write_text('{"seen": {}}')
            argv = [
                "discover", "--out", str(root / "out.json"),
                "--instances", str(root / "instances.json"),
                "--seen", str(root / "seen.json"),
                "--pages", "2", "--repos", "0", "--files-per-repo", "1",
                "--max-code-files", "200", "--max-tree-files", "0",
                "--max-candidates", "10", "--max-per-source", "10",
                "--code-budget", "60", "--retry-pages", "1",
                "--workers", "2",
            ]
            buf = io.StringIO()
            with patch.object(D, "CODE_QUERIES", [query]), \
                 patch.object(D, "gh", side_effect=fake_gh), \
                 patch.object(D, "fetch", return_value=link), \
                 patch.object(D, "repo_search", return_value=[]), \
                 patch.object(D.time, "sleep"), \
                 patch.object(sys, "argv", argv), \
                 redirect_stdout(buf):
                rc = D.main()
        self.assertEqual(rc, 0)
        output = buf.getvalue()
        self.assertIn("second pass: 100 files, missed pages [2]", output)
        self.assertIn("page 2 second pass: 50 files", output)


if __name__ == "__main__":
    unittest.main()
