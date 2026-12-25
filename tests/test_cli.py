import json
import os
import subprocess
import sys
import unittest

from helpers import ROOT, TODAY, TempDirTestCase, read, write


class MainTest(TempDirTestCase):
    """Tests of cli (MainTest)."""
    def jobs_run(self, *args):
        """
        Run the CLI with both backups disabled.

        Args:
            *args (str): Extra CLI options

        Returns:
            list: Jobs that wrote a log
        """
        logs = os.path.join(self.root, "logs" + "".join(args))
        config = write(os.path.join(self.root, "custom.json"), json.dumps({
            "name": "test",
            "discord": {"token": "t", "channel": "c", "footer": "f"},
            "dir": {"backup": os.path.join(self.root, "backup"), "logs": logs},
        }))
        subprocess.run([sys.executable, "-m", "src", "-f", config, *args],
                       cwd=ROOT, check=True, capture_output=True, timeout=60)
        return [job for job in ("DB", "FULL") if os.path.exists(os.path.join(logs, job, TODAY + ".log"))]

    def test_mode_selects_the_job(self):
        """Check: mode selects the job."""
        self.assertEqual(self.jobs_run(), ["DB", "FULL"])
        self.assertEqual(self.jobs_run("-m", "db"), ["DB"])
        self.assertEqual(self.jobs_run("-m", "full"), ["FULL"])


class EntrypointTest(TempDirTestCase):
    """Tests of cli (EntrypointTest)."""
    def setUp(self):
        """Prepare the fixtures."""
        super().setUp()
        self.calls = os.path.join(self.root, "calls")
        # args: -m src -f <config> -m <mode>
        self.fake_executable("python", (
            'echo "$@" >> "{0}"\n'
            '[ "$6" = db ] && exit "$DB_STATUS"\n'
            'exit "$FULL_STATUS"'
        ).format(self.calls))

    def run_entrypoint(self, db=0, full=0, **extra):
        """
        Run ``entrypoint.sh`` with a fake ``python``.

        Args:
            db (int): Exit status of the DB run
            full (int): Exit status of the full run
            **extra (str): Environment variables

        Returns:
            int: Exit status
        """
        env = {k: v for k, v in os.environ.items() if k != "CONFIG_LOCATION"}
        env.update(DB_STATUS=str(db), FULL_STATUS=str(full), **extra)
        return subprocess.run(["sh", "entrypoint.sh"], cwd=ROOT, env=env, timeout=60).returncode

    def test_runs_db_then_full_with_the_default_config(self):
        """Check: runs db then full with the default config."""
        self.assertEqual(self.run_entrypoint(), 0)
        self.assertEqual(read(self.calls).splitlines(), [
            "-m src -f /data/config.json -m db", "-m src -f /data/config.json -m full"])

    def test_config_location_overrides_the_default(self):
        """Check: config location overrides the default."""
        self.run_entrypoint(CONFIG_LOCATION="/x.json")
        self.assertIn("-f /x.json -m full", read(self.calls))

    def test_exits_with_the_first_failing_status(self):
        """Check: exits with the first failing status."""
        for db, full, expected in ((3, 0, 3), (0, 4, 4), (3, 4, 3)):
            with self.subTest(db=db, full=full):
                self.assertEqual(self.run_entrypoint(db, full), expected)
        self.assertEqual(len(read(self.calls).splitlines()), 6, "FULL runs even when DB fails")


if __name__ == "__main__":
    unittest.main()
