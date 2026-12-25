import os
import unittest

from helpers import EXPIRED, FullBackupTestCase, days_ago, require_tools, write

UNIQUE = "-" + "0" * 32


@require_tools("tar", "du")
class FullRetentionTest(FullBackupTestCase):
    """Tests of full retention (FullRetentionTest)."""
    def test_expired_archives_and_diff_directories_are_deleted(self):
        """Check: expired archives and diff directories are deleted."""
        expired = [
            write(self.path("FULL", EXPIRED + ".tar.gz"), "x"),
            write(self.path("FULL", EXPIRED + UNIQUE + ".tar.gz"), "x"),
            os.path.dirname(write(self.path("FULL", EXPIRED, "f"), "x")),
            os.path.dirname(write(self.path("FULL", EXPIRED + UNIQUE, "f"), "x")),
        ]
        self.run_backup()
        for path in expired:
            self.assertFalse(os.path.exists(path), path)

    def test_keep_days_sets_the_expiry_boundary(self):
        """Check: keep days sets the expiry boundary."""
        self.config.FULL_KEEP_DAYS = 10
        expired = write(self.path("FULL", days_ago(11) + ".tar.gz"), "x")
        unexpired = write(self.path("FULL", days_ago(9) + ".tar.gz"), "x")
        self.run_backup()
        self.assertFalse(os.path.exists(expired))
        self.assertTrue(os.path.exists(unexpired))

    def test_recent_and_unrelated_entries_are_kept(self):
        """Check: recent and unrelated entries are kept."""
        outside = write(os.path.join(self.root, "outside", "f"), "x")
        kept = [
            write(self.path("FULL", days_ago(2) + ".tar.gz"), "x"),
            write(self.path("FULL", days_ago(2) + UNIQUE, "f"), "x"),
            write(self.path("FULL", "latest", "f"), "x"),
            write(self.path("FULL", "known_hosts"), "x"),
            write(self.path("FULL", EXPIRED + ".txt"), "x"),
            outside,
        ]
        link = self.path("FULL", "1999-01-01")
        os.symlink(os.path.dirname(outside), link)
        self.run_backup()
        for path in kept:
            self.assertTrue(os.path.exists(path), path)
        self.assertTrue(os.path.islink(link))


if __name__ == "__main__":
    unittest.main()
