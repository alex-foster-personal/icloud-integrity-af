"""Run with: python3 -m unittest discover -s tests -v

Nothing here touches bird or fileproviderd, or installs anything. The tests that change
process priority only do so on a child process they start themselves.
"""
import contextlib
import io
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

import icloud_churn_watch as watch  # noqa: E402
import icloud_common as common  # noqa: E402
import icloud_throttle as throttle  # noqa: E402

MACOS = sys.platform == "darwin"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.log = self.tmp / "logs" / "out.log"
        for stream in (contextlib.redirect_stdout, contextlib.redirect_stderr):
            quiet = stream(io.StringIO())
            quiet.__enter__()
            self.addCleanup(quiet.__exit__, None, None, None)

    def config(self, **changes):
        values = dict(gate_minutes=1, minutes=1, interval_seconds=30, alert_percent=20)
        values.update(changes)
        lines = ["[watch]", *(f"{k} = {v}" for k, v in values.items()), f"log_file = {self.log}",
                 "[throttle]", "every_seconds = 45", f"state_dir = {self.tmp / 'state'}", f"log_file = {self.log}"]
        path = self.tmp / "config.ini"
        path.write_text("\n".join(lines))
        return str(path)


class ConfigTests(Base):
    def test_example_config_has_every_setting(self):
        config = common.Config(ROOT / "config.example.ini")
        for key in ("gate_minutes", "minutes", "interval_seconds", "alert_percent"):
            config.number("watch", key)
        config.file("watch", "log_file")
        config.file("throttle", "state_dir")
        config.file("throttle", "log_file")
        config.number("throttle", "every_seconds")

    def test_missing_file_is_a_clear_error(self):
        with self.assertRaisesRegex(common.ConfigError, "config.example.ini"):
            common.Config(self.tmp / "nope.ini")

    def test_bad_values_stop_the_watcher(self):
        for bad in ("", "abc", "0", "-1", "nan"):
            with self.subTest(bad=bad):
                self.assertEqual(watch.main(["--config", self.config(interval_seconds=bad)]), 2)


class SamplingTests(Base):
    def test_cputime_formats(self):
        self.assertAlmostEqual(common.parse_cputime("0:08.50"), 8.5)
        self.assertAlmostEqual(common.parse_cputime("604:36.00"), 36276)
        self.assertAlmostEqual(common.parse_cputime("1-02:03:04"), 93784)

    def test_restarted_daemon_counts_from_zero(self):
        self.assertAlmostEqual(watch.cpu_percent({10: 500.0}, {11: 3.0}, 30), 10.0)

    @unittest.skipUnless(MACOS, "needs macOS ps")
    def test_real_ps_finds_own_child(self):
        child = subprocess.Popen(["/bin/sleep", "30"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.assertIn(child.pid, common.daemon_cpu_seconds(("sleep",)))


class DriveFlagTests(Base):
    def read(self, *services):
        raw = plistlib.dumps({"Accounts": [{"Services": [s]} for s in services]})
        with mock.patch.object(watch.subprocess, "run", return_value=mock.Mock(stdout=raw)):
            return watch.drive_enabled()

    def test_on_off_and_unknown(self):
        on = {"Name": "MOBILE_DOCUMENTS", "Enabled": True}
        off = {"Name": "MOBILE_DOCUMENTS"}
        self.assertTrue(self.read(on))
        self.assertFalse(self.read(off))
        self.assertTrue(self.read(off, on))
        with self.assertRaises(RuntimeError):
            self.read({"Name": "SOMETHING_ELSE"})


class VerdictTests(Base):
    def run_watch(self, drive, cpu_per_sample, *flags, running=True):
        now = [0.0]
        used = [0.0]

        def sleep(seconds):
            now[0] += seconds

        def sample():
            used[0] += cpu_per_sample
            return {100: used[0]} if running else {}

        with mock.patch.object(watch.time, "monotonic", lambda: now[0]), \
                mock.patch.object(watch.time, "sleep", sleep), \
                mock.patch.object(watch, "drive_enabled", drive), \
                mock.patch.object(watch, "daemon_cpu_seconds", sample):
            code = watch.main(["--config", self.config(), *flags])
        lines = self.log.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        return code, lines[0]

    def test_quiet_is_clean(self):
        code, line = self.run_watch(lambda: False, 1.0)
        self.assertEqual(code, 0)
        self.assertIn("CLEAN drive=off samples=2", line)

    def test_busy_is_alert(self):
        code, line = self.run_watch(lambda: False, 15.0)
        self.assertEqual(code, 1)
        self.assertIn("peak=50.0%", line)

    def test_drive_left_on_is_never_a_pass(self):
        code, line = self.run_watch(lambda: True, 0.0)
        self.assertEqual(code, 3)
        self.assertIn("still ON", line)

    def test_drive_turned_back_on_is_never_a_pass(self):
        code, line = self.run_watch(mock.Mock(side_effect=[False, True]), 0.0)
        self.assertEqual(code, 3)
        self.assertIn("back ON", line)

    def test_unwritable_log_keeps_the_verdict(self):
        self.log.mkdir(parents=True)
        out = io.StringIO()
        with mock.patch.object(watch, "run", return_value=(0, "CLEAN", "detail")), contextlib.redirect_stdout(out):
            self.assertEqual(watch.main(["--config", self.config()]), 0)
        self.assertIn("[CLEAN] detail", out.getvalue())

    def test_failed_probe_is_inconclusive(self):
        code, line = self.run_watch(mock.Mock(side_effect=RuntimeError("cannot tell")), 0.0)
        self.assertEqual(code, 3)
        self.assertIn("cannot tell", line)

    def test_nothing_to_measure_is_never_a_pass(self):
        code, line = self.run_watch(lambda: False, 0.0, running=False)
        self.assertEqual(code, 3)
        self.assertIn("nothing to measure", line)

    def test_no_gate_skips_the_drive_check(self):
        code, line = self.run_watch(mock.Mock(side_effect=AssertionError), 1.0, "--no-gate")
        self.assertEqual(code, 0)
        self.assertIn("drive=not-checked", line)


class ThrottleTests(Base):
    def apply(self, pids, refused=()):
        with mock.patch.object(throttle, "set_background", return_value=list(refused)):
            return throttle.throttle(pids, self.tmp / "state", self.log)

    def test_logs_only_when_the_pids_change(self):
        self.assertEqual(self.apply([10, 11]), 0)
        self.assertEqual(self.apply([10, 11]), 0)
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.apply([10, 12])
        self.assertEqual(len(self.log.read_text().splitlines()), 2)

    def test_nothing_running_is_quiet(self):
        self.assertEqual(self.apply([]), 0)
        self.assertFalse(self.log.exists())

    def test_refusal_is_reported_and_not_logged_as_success(self):
        self.assertEqual(self.apply([10], refused=[10]), 1)
        text = self.log.read_text()
        self.assertIn("[ERROR] taskpolicy failed for pids: 10", text)
        self.assertNotIn("[OK]", text)

    @unittest.skipUnless(MACOS and shutil.which("taskpolicy"), "needs macOS taskpolicy")
    def test_real_taskpolicy_lowers_and_restores_a_child(self):
        child = subprocess.Popen(["/bin/sleep", "30"])
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)

        def priority():
            return int(subprocess.check_output(["/bin/ps", "-o", "pri=", "-p", str(child.pid)]))

        before = priority()
        self.assertEqual(throttle.throttle([child.pid], self.tmp / "state", self.log), 0)
        self.assertLess(priority(), before)
        self.assertEqual(throttle.set_background([child.pid], False), [])
        self.assertEqual(priority(), before)

    @unittest.skipUnless(MACOS, "needs macOS")
    def test_launch_agent_contents(self):
        path = Path(self.config())
        agent = plistlib.loads(throttle.launch_agent(common.Config(path)))
        self.assertEqual(agent["Label"], common.LABEL)
        self.assertEqual(agent["StartInterval"], 45)
        self.assertEqual(agent["ProgramArguments"][1:], [str(ROOT / "icloud_throttle.py"), "--config", str(path)])


if __name__ == "__main__":
    unittest.main()
