"""Tests for qnxbench — run with: python3 -m unittest discover -s tests -v"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from qnxbench import __version__
from qnxbench.cli import main
from qnxbench.probe import parse_log, verdict
from qnxbench.report import render_json, render_text
from qnxbench.trace import parse_trace

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "fixtures" / "rtprobe-sample.log"
TRACE_FIXTURE = REPO / "fixtures" / "trace-sample.txt"


class TestProbeParsing(unittest.TestCase):
    def test_fixture_parses_complete(self):
        result = parse_log(FIXTURE.read_text())
        self.assertTrue(result.complete)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.start["period_ms"], 10)
        self.assertEqual(result.start["duration_s"], 5)
        self.assertEqual(len(result.ticks), 5)
        s = result.summary
        self.assertEqual(s.samples, 500)
        self.assertEqual(s.missed, 3)
        self.assertAlmostEqual(s.missed_pct, 0.60)
        self.assertAlmostEqual(s.jitter_us_p50, -1313.3)

    def test_empty_log_is_incomplete(self):
        result = parse_log("")
        self.assertFalse(result.complete)
        self.assertIn("no RTPROBE_START line found", result.errors)
        self.assertIn("no RTPROBE_SUMMARY line found", result.errors)

    def test_truncated_log_without_done(self):
        text = FIXTURE.read_text().replace("RTPROBE_DONE ok=1\n", "")
        result = parse_log(text)
        self.assertFalse(result.complete)
        self.assertIsNotNone(result.summary)  # summary present, DONE missing
        self.assertIn("no RTPROBE_DONE ok=1 line found", result.errors)

    def test_boot_noise_is_ignored(self):
        text = ("QNX 8.0.0\nStarting sshd\n# \n" + FIXTURE.read_text()
                + "# \n")
        result = parse_log(text)
        self.assertTrue(result.complete)

    def test_verdict_passes_fixture(self):
        result = parse_log(FIXTURE.read_text())
        passed, reasons = verdict(result)
        self.assertTrue(passed)
        self.assertIn("500 samples", reasons[0])

    def test_verdict_fails_high_missed_pct(self):
        text = FIXTURE.read_text().replace(
            "missed=3 missed_pct=0.60", "missed=60 missed_pct=12.00"
        )
        result = parse_log(text)
        passed, reasons = verdict(result)
        self.assertFalse(passed)
        self.assertIn("12.00%", reasons[0])


class TestReport(unittest.TestCase):
    def test_text_report(self):
        result = parse_log(FIXTURE.read_text())
        passed, reasons = verdict(result)
        text = render_text(result, passed, reasons)
        self.assertIn("VERDICT: PASS", text)
        self.assertIn("p95", text)
        self.assertIn("QEMU/TCG", text)

    def test_json_report(self):
        result = parse_log(FIXTURE.read_text())
        passed, reasons = verdict(result)
        data = json.loads(render_json(result, passed, reasons))
        self.assertEqual(data["verdict"], "PASS")
        self.assertEqual(data["summary"]["samples"], 500)
        self.assertEqual(data["summary"]["missed"], 3)


class TestTraceParsing(unittest.TestCase):
    def test_trace_fixture(self):
        result = parse_trace(TRACE_FIXTURE.read_text())
        self.assertEqual(result.cycles_per_sec, 2648529944)
        self.assertEqual(result.total_events, 11)
        self.assertEqual(len(result.threads), 2)
        rt = result.threads[(725013, 4)]
        self.assertEqual(rt.name, "rtprobe")
        self.assertEqual(rt.priority, 20)
        self.assertEqual(rt.policy, 1)  # SCHED_FIFO
        self.assertEqual(rt.states.get("THRUNNING"), 3)
        # First ready-wait: 0x128acf8778 - 0x128a920384 cycles ~= 1.52 ms
        self.assertAlmostEqual(rt.ready_wait_us_max, 1516.0, delta=50.0)

    def test_empty_trace(self):
        result = parse_trace("")
        self.assertEqual(result.total_events, 0)
        self.assertIn("no trace events parsed", result.errors)


class TestCli(unittest.TestCase):
    def test_version(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_check_without_sdp_reports_problem(self):
        rc = main(["check", "--sdp", "/nonexistent-sdp-dir"])
        self.assertEqual(rc, 2)

    def test_run_without_sdp_is_env_error(self):
        rc = main(["run", "--sdp", "/nonexistent-sdp-dir",
                   "--work", tempfile.mkdtemp()])
        self.assertEqual(rc, 2)

    def test_simulate_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            rc = main(["simulate", "--work", str(Path(tmp) / "work"),
                       "--out", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue((out / "report.txt").is_file())
            self.assertTrue((out / "report.json").is_file())
            data = json.loads((out / "report.json").read_text())
            self.assertEqual(data["verdict"], "PASS")
            self.assertIn("SIMULATED", data["target"])


class TestEnvDetection(unittest.TestCase):
    def test_fake_sdp_dir_detected(self):
        from qnxbench.env import detect
        with tempfile.TemporaryDirectory() as tmp:
            sdp = Path(tmp) / "qnx800"
            (sdp / "host" / "linux" / "x86_64" / "usr" / "bin").mkdir(parents=True)
            (sdp / "qnxsdp-env.sh").write_text("# fake env\n")
            qcc = sdp / "host" / "linux" / "x86_64" / "usr" / "bin" / "qcc"
            qcc.write_text("#!/bin/sh\n")
            qcc.chmod(0o755)
            env = detect(str(sdp))
            self.assertEqual(env.sdp_dir, sdp)
            self.assertEqual(env.qcc, qcc)
            # mkqnximage missing -> problem recorded, not ready
            self.assertFalse(env.ready)
            self.assertTrue(any("mkqnximage" in p for p in env.problems))


if __name__ == "__main__":
    unittest.main()
