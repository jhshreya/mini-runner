import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from logic import merge_fleet, new_failures, parse_ts, queue_summary, trend  # noqa: E402

NOW = parse_ts("2026-11-26T12:00:00Z")


def iso(secs_before):
    import datetime as dt
    return dt.datetime.fromtimestamp(NOW - secs_before, dt.timezone.utc).isoformat()


def pl(project, state, ref="main", forge="github", id_=1, jobs=()):
    return {"forge": forge, "project": project, "ref": ref, "state": state, "id": id_,
            "stages": [{"name": "s", "jobs": list(jobs)}]}


class ParseTs(unittest.TestCase):
    def test_parse_ts_offsets(self):
        self.assertEqual(parse_ts("2026-11-26T03:00:00Z"), parse_ts("2026-11-26T00:00:00-03:00"))
        self.assertEqual(round(parse_ts("2026-11-26T03:00:00.123+00:00")), parse_ts("2026-11-26T03:00:00Z"))
        self.assertIsNone(parse_ts(None))
        self.assertIsNone(parse_ts("garbage"))


class Trend(unittest.TestCase):
    def test_trend_dots_order_and_cap(self):
        runs = [{"state": "failed", "secs": 5}] + [{"state": "ok", "secs": 10}] * 24
        t = trend(runs, NOW)
        self.assertEqual(len(t["dots"]), 20)
        self.assertEqual(t["dots"][-1], "failed")

    def test_trend_median_needs_five(self):
        self.assertIsNone(trend([{"state": "ok", "secs": 10}] * 4, NOW)["median_secs"])
        self.assertFalse(trend([{"state": "ok", "secs": 10}] * 4, NOW)["slow"])
        runs = [{"state": "ok", "secs": s} for s in (10, 20, 30, 40, 50)]
        self.assertEqual(trend(runs, NOW)["median_secs"], 30)

    def test_trend_slow(self):
        base = [{"state": "ok", "secs": s} for s in (10, 20, 30, 40, 50)]
        self.assertTrue(trend([{"state": "running", "secs": 61}] + base, NOW)["slow"])
        self.assertFalse(trend([{"state": "running", "secs": 60}] + base, NOW)["slow"])

    def test_trend_empty(self):
        self.assertEqual(trend([], NOW), {"dots": [], "median_secs": None, "slow": False})


class Queue(unittest.TestCase):
    def test_queue_summary(self):
        p = [pl("a", "queued", jobs=[{"name": "x", "state": "queued", "queued_since": iso(120)},
                                     {"name": "y", "state": "queued", "queued_since": iso(30)},
                                     {"name": "z", "state": "ok"}])]
        self.assertEqual(queue_summary(p, NOW), {"count": 2, "oldest_secs": 120})
        self.assertEqual(queue_summary([pl("a", "ok")], NOW), {"count": 0, "oldest_secs": None})

    def test_queue_counts_only_jobs_ready_for_a_runner(self):
        # 2 validate jobs pending, the later stages created long ago (behind the first stage)
        jobs = [{"name": "validate-a", "state": "queued", "ready": True, "queued_since": iso(40)},
                {"name": "validate-b", "state": "queued", "ready": True, "queued_since": iso(25)}]
        jobs += [{"name": f"later-{i}", "state": "queued", "ready": False, "queued_since": iso(300)} for i in range(7)]
        self.assertEqual(queue_summary([pl("acme/api", "running", jobs=jobs)], NOW), {"count": 2, "oldest_secs": 40})

    def test_queue_ignores_a_pipeline_with_only_pending_jobs(self):
        p = [pl("a", "running", jobs=[{"name": "deploy", "state": "queued", "ready": False, "queued_since": iso(900)}])]
        self.assertEqual(queue_summary(p, NOW), {"count": 0, "oldest_secs": None})

    def test_queue_job_without_ready_key_counts(self):
        p = [pl("a", "queued", jobs=[{"name": "x", "state": "queued", "queued_since": iso(60)}])]
        self.assertEqual(queue_summary(p, NOW), {"count": 1, "oldest_secs": 60})


class Fleet(unittest.TestCase):
    def test_merge_fleet_dedupes_and_marks_busy(self):
        rep = [{"name": "phone-runner", "forge": "github", "online": True, "busy": False},
               {"name": "phone-runner", "forge": "github", "online": True, "busy": False},
               {"name": "phone-runner", "forge": "gitlab.example.com", "online": True, "busy": None},
               {"name": "build-box", "forge": "github", "online": True, "busy": False}]
        p = [pl("o/app", "running", jobs=[{"name": "unit", "state": "running", "runner": "build-box"}])]
        f = {r["name"]: r for r in merge_fleet(rep, p)}
        self.assertEqual(len(f), 2)
        self.assertEqual(f["phone-runner"]["forges"], ["github", "gitlab.example.com"])
        self.assertEqual(f["phone-runner"]["status"], "idle")
        self.assertEqual(f["build-box"]["status"], "busy")
        self.assertEqual(f["build-box"]["job"], "unit")

    def test_merge_fleet_offline(self):
        rep = [{"name": "a", "forge": "github", "online": True, "busy": False},
               {"name": "cloud-runner-1", "forge": "gitlab.example.com", "online": False, "busy": None}]
        f = merge_fleet(rep, [])
        self.assertEqual(f[0]["name"], "cloud-runner-1")
        self.assertEqual(f[0]["status"], "offline")

    def test_merge_fleet_busy_flag_without_job(self):
        f = merge_fleet([{"name": "a", "forge": "github", "online": True, "busy": True}], [])
        self.assertEqual(f[0]["status"], "busy")
        self.assertIsNone(f[0]["job"])

    def test_merge_fleet_infers_when_missing(self):
        p = [pl("o/mobile", "running", jobs=[{"name": "gradle", "state": "running", "runner": "build-box-2"},
                                             {"name": "lint", "state": "ok", "runner": "other"}])]
        f = {r["name"]: r for r in merge_fleet([], p)}
        self.assertEqual(f["build-box-2"]["status"], "busy")
        self.assertEqual(f["other"]["status"], "idle")


class Failures(unittest.TestCase):
    def test_new_failures_ignores_seen(self):
        p = [pl("o/app", "failed", ref="main", id_=7)]
        key = "github:o/app:7"
        self.assertEqual(new_failures(p, {key}), [])
        self.assertEqual(new_failures([pl("o/app", "failed", ref="feature/x", id_=8)], set()), [])
        out = new_failures([pl("o/app", "failed", ref="staging", id_=9)], set())
        self.assertEqual(out, [{"key": "github:o/app:9", "project": "o/app", "ref": "staging"}])

    def test_new_failures_skips_stale_when_window_given(self):
        old = {**pl("o/old", "failed", ref="staging", id_=1), "updated": iso(170 * 86400)}
        fresh = {**pl("o/fresh", "failed", ref="staging", id_=2), "updated": iso(3 * 3600)}
        undated = pl("o/undated", "failed", ref="staging", id_=3)
        out = new_failures([old, fresh, undated], set(), now=NOW, max_age=36 * 3600)
        self.assertEqual([f["project"] for f in out], ["o/fresh", "o/undated"])
        self.assertEqual(len(new_failures([old, fresh], set())), 2)  # no window, as before

    def test_first_run_marks_without_alarm(self):
        p = [pl("o/app", "failed", id_=7)]
        self.assertEqual(new_failures(p, set()), new_failures(p, set()))


if __name__ == "__main__":
    unittest.main()
