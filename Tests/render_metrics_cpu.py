"""Syntetyczne testy CPU dla Tests/render_metrics.py — bez GPU i nvidia-smi."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
import render_metrics as rm  # noqa: E402

SCRIPT = ROOT / "Tests" / "render_metrics.py"
HEADER = "q,relay_ns,apply_ns,backbuffer_ns\n"
MS = 1_000_000


def timing_row(q, relay_ms=0.0, apply_ms=0.5, backbuffer_ms=2.0):
    base = q * 10 * MS
    return (f"{q},{base + int(relay_ms * MS)},{base + int(apply_ms * MS)},"
            f"{base + int(backbuffer_ms * MS)}\n")


def archival_timing_row(q, big_ms=32_000_000):
    """relay z małego zegara archiwalnego, apply/bufor z dużego monotonicznego."""
    relay = q * 10 * MS
    apply_ = (big_ms + q * 10) * MS + 500_000
    backbuffer = (big_ms + q * 10) * MS + 2 * MS
    return f"{q},{relay},{apply_},{backbuffer}\n"


def run_cli(*args, stdin=None):
    return subprocess.run([sys.executable, str(SCRIPT), *args],
                          capture_output=True, text=True, input=stdin)


class PercentileTest(unittest.TestCase):
    def test_known_values(self):
        self.assertIsNone(rm.percentile([], 50))
        self.assertEqual(rm.percentile([5], 95), 5)
        data = [float(v) for v in range(1, 101)]
        self.assertAlmostEqual(rm.percentile(data, 50), 50.5)
        self.assertAlmostEqual(rm.percentile(data, 95), 95.05)


class GpuTest(unittest.TestCase):
    def test_parse_and_summarize(self):
        text = ("2026/12/30 21:00:00.000, 1000, 10\n"
                "2026/12/30 21:00:00.500, 2000 MiB, 20 %\n"
                "2026/12/30 21:00:01.000, N/A, 30\n"
                "\n")
        samples, errors = rm.parse_gpu_csv(text)
        self.assertEqual(samples, [("2026/12/30 21:00:00.000", 1000, 10),
                                   ("2026/12/30 21:00:00.500", 2000, 20)])
        self.assertEqual(len(errors), 1)
        summary = rm.summarize_gpu(samples, len(errors))
        self.assertEqual(summary["n"], 2)
        self.assertEqual(summary["errors"], 1)
        self.assertEqual(summary["memory_mib"], (2, 1500.0, 1950.0))
        self.assertEqual(summary["memory_max"], 2000)
        self.assertEqual(summary["util_pct"], (2, 15.0, 19.5))
        self.assertIn("całe GPU", summary["scope"])
        self.assertIn("nie per-proces", summary["scope"])

    def test_sample_gpu_with_fake_clock_and_query(self):
        clock = [0.0]
        calls = [0]

        def query():
            calls[0] += 1
            if calls[0] == 2:
                raise OSError("sztuczna awaria")
            return f"2026/12/30 21:00:0{calls[0]}.000, {calls[0] * 100}, {calls[0] * 10}\n"

        samples, errors = rm.sample_gpu(
            2.0, 1.0, query_fn=query, monotonic=lambda: clock[0],
            sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        self.assertEqual([s[1] for s in samples], [100, 300])
        self.assertEqual(len(errors), 1)
        with self.assertRaises(ValueError):
            rm.sample_gpu(0)


class TimingTest(unittest.TestCase):
    def test_clean_series(self):
        text = HEADER + "".join(timing_row(q) for q in range(5))
        summary = rm.summarize_timing(rm.parse_timing(text))
        self.assertEqual(summary["n"], 5)
        self.assertEqual(summary["defects"], [])
        self.assertEqual(summary["missing_count"], 0)
        self.assertEqual(summary["buffer_intervals_ms"], (4, 10.0, 10.0))
        self.assertEqual(summary["relay_to_backbuffer_ms"], (5, 2.0, 2.0))
        self.assertEqual(summary["relay_to_apply_ms"], (5, 0.5, 0.5))
        self.assertEqual(summary["apply_to_backbuffer_ms"], (5, 1.5, 1.5))

    def test_replay_omits_relay_stats(self):
        text = HEADER + "".join(archival_timing_row(q) for q in range(5))
        plain = rm.summarize_timing(rm.parse_timing(text))
        self.assertEqual(plain["relay_to_backbuffer_ms"][0], 5)
        self.assertGreater(plain["relay_to_backbuffer_ms"][1], 30_000_000)
        summary = rm.summarize_timing(rm.parse_timing(text), replay=True)
        self.assertIsNone(summary["relay_to_backbuffer_ms"])
        self.assertIsNone(summary["relay_to_apply_ms"])
        self.assertEqual(summary["buffer_intervals_ms"], (4, 10.0, 10.0))
        self.assertEqual(summary["apply_to_backbuffer_ms"], (5, 1.5, 1.5))
        self.assertEqual(summary["defects"], [])

    def test_defects_and_missing_q(self):
        text = (HEADER + timing_row(0) + timing_row(1)
                + timing_row(1)                                # duplikat q
                + f"3,{-MS},0,{MS}\n"                         # ujemny relay
                + f"4,{5 * MS},{MS},{6 * MS}\n"               # relay>apply
                + "5,foo,0,1\n"                               # nie liczba
                + f"6,{5 * MS},{5_500_000},{11 * MS}\n")     # cofnięty relay i bufor
        parsed = rm.parse_timing(text)
        summary = rm.summarize_timing(parsed)
        self.assertEqual(summary["n"], 3)
        self.assertGreaterEqual(summary["n_invalid_rows"], 3)
        self.assertEqual(summary["missing_ranges"], [(2, 3), (5, 5)])
        self.assertEqual(summary["missing_count"], 3)
        joined = "\n".join(summary["defects"])
        self.assertIn("duplikat q=1", joined)
        self.assertIn("ujemny czas", joined)
        self.assertIn("relay>apply>backbuffer", joined)
        self.assertIn("nie jest liczbą całkowitą", joined)
        self.assertIn("nienarastający backbuffer_ns", joined)
        self.assertEqual(summary["buffer_intervals_ms"][0], 1)  # cofnięty odstęp wykluczony

    def test_empty_and_bad_header(self):
        for text in ("", "a,b,c\n1,2,3\n", HEADER):
            summary = rm.summarize_timing(rm.parse_timing(text))
            self.assertEqual(summary["n"], 0)
            self.assertIsNone(summary["buffer_intervals_ms"])
            self.assertIsNone(summary["relay_to_backbuffer_ms"])

    def test_cli_clean_and_defective(self):
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean.csv"
            clean.write_text(HEADER + "".join(timing_row(q) for q in range(3)))
            ok = run_cli("--timing-csv", str(clean))
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("nie FPS", ok.stdout)
            self.assertIn("relay→bufor: n=3 p50=2.000 ms p95=2.000 ms", ok.stdout)

            bad = Path(tmp) / "bad.csv"
            bad.write_text(HEADER + timing_row(0) + timing_row(2))
            failed = run_cli("--timing-csv", str(bad))
            self.assertEqual(failed.returncode, 1)
            self.assertIn("brakujące q: 1", failed.stdout)
            self.assertNotIn("Traceback", failed.stderr)

            missing = run_cli("--timing-csv", str(Path(tmp) / "nie-ma.csv"))
            self.assertEqual(missing.returncode, 2)

            empty = run_cli("--timing-csv", "-", stdin="")
            self.assertEqual(empty.returncode, 1)
            self.assertIn("brak danych", empty.stdout)

    def test_cli_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            archival = Path(tmp) / "archival.csv"
            archival.write_text(HEADER + "".join(
                archival_timing_row(q) for q in range(3)))
            replay = run_cli("--timing-csv", str(archival), "--replay")
            self.assertEqual(replay.returncode, 0, replay.stdout + replay.stderr)
            self.assertNotIn("relay→bufor", replay.stdout)
            self.assertNotIn("relay→apply", replay.stdout)
            self.assertNotIn("32000000", replay.stdout)
            self.assertIn("odstępy gotowych buforów: n=2 p50=10.000 ms p95=10.000 ms",
                          replay.stdout)
            self.assertIn("apply→bufor: n=3 p50=1.500 ms p95=1.500 ms", replay.stdout)

            wrong_mode = run_cli("--seconds", "1", "--replay")
            self.assertEqual(wrong_mode.returncode, 2)


if __name__ == "__main__":
    unittest.main()
