import os
import unittest
from unittest import mock

from helpers import EXPIRED, BackupTestCase, days_ago, write
from src import __main__ as backup


class DBRetentionTest(BackupTestCase):
    """Tests of db retention (DBRetentionTest)."""
    def dump(self, date, table):
        """
        Create a dump file.

        Args:
            date (str): Date directory
            table (str): Table name

        Returns:
            str: Dump path
        """
        return write(self.path("DB", date, "db", table + ".sql.gz"), "x")

    def cleanup(self):
        """Run the DB backup with no tables, so that only the cleanup acts."""
        connection = mock.MagicMock(open=True)
        connection.cursor.return_value.__enter__.return_value.fetchall.return_value = []
        with mock.patch.object(backup, "get_connection", return_value=connection):
            backup.DBBackup().process(self.config)

    def test_keeps_the_newest_dump_of_every_table(self):
        """Check: keeps the newest dump of every table."""
        only_copy = self.dump(EXPIRED, "static")
        superseded = self.dump(EXPIRED, "changing")
        newest = self.dump("2000-01-02", "changing")
        stray = write(self.path("DB", EXPIRED, "conf"), "x")
        self.cleanup()
        self.assertTrue(os.path.exists(only_copy))
        self.assertTrue(os.path.exists(newest))
        self.assertFalse(os.path.exists(superseded))
        self.assertFalse(os.path.exists(stray))

    def test_same_name_elsewhere_does_not_supersede_a_dump(self):
        """Check: same name elsewhere does not supersede a dump."""
        only_copy = self.dump(EXPIRED, "static")
        write(self.path("DB", "2000-01-02", "otherdb", "static.sql.gz"), "x")
        self.dump("2000-01-02", "other")
        self.cleanup()
        self.assertTrue(os.path.exists(only_copy))

    def test_keep_days_sets_the_expiry_boundary(self):
        """Check: keep days sets the expiry boundary."""
        self.config.DB_KEEP_DAYS = 10
        expired = self.dump(days_ago(11), "table")
        unexpired = self.dump(days_ago(9), "table")
        self.dump(days_ago(1), "table")
        self.cleanup()
        self.assertFalse(os.path.exists(expired))
        self.assertTrue(os.path.exists(unexpired))

    def test_earlier_dumps_do_not_supersede_a_later_one(self):
        """Check: only later dates supersede a dump, whatever the cleanup order."""
        self.dump(EXPIRED, "table")
        newest = self.dump("2000-01-02", "table")
        self.assertEqual(backup.prune_expired_date_dir(self.path("DB"), "2000-01-02"), 1)
        self.assertTrue(os.path.exists(newest))

    def test_emptied_directories_are_removed(self):
        """Check: emptied directories are removed."""
        self.dump(EXPIRED, "table")
        self.dump(days_ago(1), "table")
        self.cleanup()
        self.assertFalse(os.path.exists(self.path("DB", EXPIRED)))

    def test_unexpired_and_unrelated_entries_are_untouched(self):
        """Check: unexpired and unrelated entries are untouched."""
        recent = self.dump(days_ago(2), "table")
        self.dump(days_ago(1), "table")
        manual = self.dump("manual", "table")
        outside = write(os.path.join(self.root, "outside", "db", "table.sql.gz"), "x")
        os.symlink(os.path.join(self.root, "outside"), self.path("DB", "1999-01-01"))
        self.cleanup()
        for path in (recent, manual, outside):
            self.assertTrue(os.path.exists(path), path)
        self.assertTrue(os.path.islink(self.path("DB", "1999-01-01")))


if __name__ == "__main__":
    unittest.main()
