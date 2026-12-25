import os
import shlex
import tarfile
import unittest

from helpers import EXPIRED, TODAY, FullBackupTestCase, read, require_tools, write


@require_tools("tar", "du")
class FullBackupTest(FullBackupTestCase):
    """Tests of full backup (FullBackupTest)."""
    def test_rsync_command_reflects_the_config(self):
        """Check: rsync command reflects the config."""
        self.run_backup()
        command, kwargs = self.rsync_calls[0]
        args = shlex.split(command)
        for flag, value in (("-h", "host"), ("-r", "2222"), ("-u", "user"), ("-i", "/keys/id"),
                            ("-k", "yes"), ("-f", "/source"), ("-o", self.path("FULL"))):
            self.assertEqual(args[args.index(flag) + 1], value, flag)
        self.assertNotIn("ssh-secret", command)
        self.assertEqual(kwargs["env"]["SSH_PASSPHRASE"], "ssh-secret")
        self.assertNotIn("ssh-secret", read(os.path.join(self.config.LOG_DIR, "FULL", TODAY + ".log")))

    def test_ignores_file_exists_only_during_the_run(self):
        """Check: ignores file exists only during the run."""
        self.config.FULL_IGNORES = ["/proc", "*.tmp"]
        seen = []
        self.on_rsync = lambda diff: seen.append(read(self.path("FULL", "ignores")))
        self.run_backup()
        self.assertEqual(seen, ["/proc\n*.tmp"])
        self.assertFalse(os.path.exists(self.path("FULL", "ignores")))

    def test_changes_are_archived_and_success_notifies_once(self):
        """Check: changes are archived and success notifies once."""
        self.on_rsync = lambda diff: write(os.path.join(diff, "old.txt"), "old content")
        self.run_backup()
        [archive] = self.archives()
        self.assertRegex(os.path.basename(archive), "^" + TODAY + r"-[0-9a-f]{32}\.tar\.gz$")
        with tarfile.open(archive, "r:gz") as tar:
            member = next(m for m in tar.getmembers() if m.name.endswith("/old.txt"))
            self.assertEqual(tar.extractfile(member).read(), b"old content")
        self.assertFalse(os.path.exists(os.path.join(archive[:-len(".tar.gz")], "old.txt")))
        self.assertEqual(self.titles(), [":o: Backup complete!"])

    def test_same_day_rerun_keeps_the_first_archive(self):
        """Check: same day rerun keeps the first archive."""
        self.on_rsync = lambda diff: write(os.path.join(diff, "old.txt"), "old content")
        self.run_backup()
        [first] = self.archives()
        with open(first, "rb") as f:
            original = f.read()
        self.on_rsync = lambda diff: None
        self.run_backup()
        self.assertEqual(len(self.archives()), 2)
        with open(first, "rb") as f:
            self.assertEqual(f.read(), original)

    def assert_failure_keeps_old_archive(self, reason):
        """
        Run a failing backup and check the notification and skipped cleanup.

        Args:
            reason (str): Expected notification message
        """
        old = write(self.path("FULL", EXPIRED + ".tar.gz"), "old")
        diffs = []
        self.on_rsync = lambda diff: diffs.append(write(os.path.join(diff, "old.txt"), "old content"))
        self.run_failing_backup()
        self.assertTrue(os.path.exists(diffs[0]), "old versions must survive a failure")
        self.notify.assert_called_once_with(self.config, ":x: Backup failed.", 0xFF0000, reason)
        self.assertTrue(os.path.exists(old), "cleanup must be skipped")

    def test_rsync_failure_is_reported_and_skips_cleanup(self):
        """Check: rsync failure is reported and skips cleanup."""
        self.rsync_status = 23
        self.assert_failure_keeps_old_archive("rsync command failed.")

    def test_tar_failure_is_reported_and_skips_cleanup(self):
        """Check: tar failure is reported and skips cleanup."""
        self.fake_executable("tar", 'echo "tar: boom" >&2\nexit 2')
        self.assert_failure_keeps_old_archive("tar command failed.")

    def test_disabled_does_nothing(self):
        """Check: disabled does nothing."""
        self.config.FULL_ENABLE = False
        self.run_backup()
        self.assertEqual(self.rsync_calls, [])
        self.notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
