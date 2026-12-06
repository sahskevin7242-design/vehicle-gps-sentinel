"""CLI entry point against the synthetic demo files."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support
from gps_sentinel.cli import main


class CliTests(unittest.TestCase):
    def test_module_json_report(self):
        result = self._run(
            "fixtures/demo_track.csv",
            "--geofence",
            "fixtures/depot.json",
            "--speed-limit",
            "80",
            "--format",
            "json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["tool"], "gps-sentinel")
        self.assertEqual(payload["version"], "0.1.0")
        self.assertEqual(payload["alert_count"], 5)
        self.assertEqual(
            payload["alerts_by_type"],
            {
                "geofence_enter": 1,
                "geofence_exit": 1,
                "gps_jump": 1,
                "ignition_off_movement": 1,
                "speeding": 1,
            },
        )
        self.assertEqual(result.stderr, "")

    def test_text_report_names_each_alert(self):
        result = self._run(
            "fixtures/demo_track.gpx",
            "--geofence",
            "fixtures/depot.json",
            "--speed-limit",
            "80",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        for label in (
            "gps_jump",
            "geofence_exit",
            "geofence_enter",
            "ignition_off_movement",
            "speeding",
            "DEMO-001",
            "Fictional depot",
        ):
            self.assertIn(label, result.stdout)

    def test_fail_on_alert_and_clean_success(self):
        failed = self._run(
            "fixtures/demo_track.csv",
            "--geofence",
            "fixtures/depot.json",
            "--speed-limit",
            "80",
            "--fail-on-alert",
        )
        self.assertEqual(failed.returncode, 1)
        self.assertIn("Alerts: 5", failed.stdout)

        clean = self._run(
            "fixtures/clean_track.csv",
            "--geofence",
            "fixtures/depot.json",
            "--speed-limit",
            "80",
            "--fail-on-alert",
        )
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertIn("No alerts.", clean.stdout)

    def test_output_file_and_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "report.json"
            code = main(
                [
                    str(support.FIXTURES / "clean_track.csv"),
                    "--format",
                    "json",
                    "--output",
                    str(destination),
                    "--speed-limit",
                    "80",
                    "--geofence",
                    str(support.FIXTURES / "depot.json"),
                ]
            )
            self.assertEqual(code, 0)
            payload = json.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(payload["alert_count"], 0)

        missing = self._run("fixtures/missing.csv")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("error:", missing.stderr)

        bad_limit = self._run("fixtures/clean_track.csv", "--speed-limit", "0")
        self.assertEqual(bad_limit.returncode, 2)

    def test_help_lists_csv_columns(self):
        result = self._run("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("timestamp", result.stdout)
        self.assertIn("speed_kmh", result.stdout)
        self.assertIn("ignition", result.stdout)

    def _run(self, *args):
        env = os.environ.copy()
        env["PYTHONPATH"] = str(support.SRC)
        return subprocess.run(
            [sys.executable, "-m", "gps_sentinel", *args],
            cwd=support.ROOT,
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )


if __name__ == "__main__":
    unittest.main()
