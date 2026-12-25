import gzip
import os
import unittest
from unittest import mock

from pymysql import MySQLError

from helpers import EXPIRED, TODAY, BackupTestCase, days_ago, read, require_tools, write
from src import __main__ as backup


@require_tools("gzip", "zdiff")
class DBBackupTest(BackupTestCase):
    """Tests of db backup (DBBackupTest)."""
    def setUp(self):
        """Prepare the fixtures."""
        super().setUp()
        self.calls = os.path.join(self.root, "calls")
        # args: --defaults-file=<conf> --single-transaction <database> <table>
        self.fake_executable("mysqldump", (
            'conf="${{1#--defaults-file=}}"\n'
            'echo "$3.$4 $(stat -c %a "$conf")" >> {0}\n'
            '[ "$4" = broken ] && {{ echo partial; exit 1; }}\n'
            'echo "data of $3.$4"\n'
            'echo "-- Dump completed on $(date +%s%N)"'
        ).format(self.calls))
        self.connection = mock.MagicMock(open=True)
        connect = mock.patch.object(backup, "get_connection", return_value=self.connection)
        self.connect = connect.start()
        self.addCleanup(connect.stop)
        self.tables(("db", "table"))

    def tables(self, *pairs):
        """
        Set the tables the fake server reports.

        Args:
            *pairs (tuple): ``(database, table)`` pairs
        """
        cursor = self.connection.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [{"TABLE_SCHEMA": d, "TABLE_NAME": t} for d, t in pairs]

    def dump_path(self, date=TODAY, database="db", table="table"):
        """
        Build the path of a dump.

        Args:
            date (str): Date directory
            database (str): Database name
            table (str): Table name

        Returns:
            str: Dump path
        """
        return self.path("DB", date, database, table + ".sql.gz")

    def old_dump(self, date, content, **kwargs):
        """
        Create an earlier gzipped dump.

        Args:
            date (str): Date directory
            content (str): Data line
            **kwargs: ``database`` and ``table``

        Returns:
            str: Dump path
        """
        text = content + "\n-- Dump completed on long ago\n"
        return write(self.dump_path(date, **kwargs), gzip.compress(text.encode()))

    def run_backup(self):
        """Run the backup."""
        backup.DBBackup().process(self.config)

    def run_failing_backup(self):
        """Run the backup and expect exit status 1."""
        with self.assertRaises(SystemExit) as cm:
            self.run_backup()
        self.assertEqual(cm.exception.code, 1)

    def dumped(self):
        """
        List the tables passed to ``mysqldump``.

        Returns:
            list: ``database.table`` names
        """
        return [line.split()[0] for line in read(self.calls).splitlines()]

    def test_dumps_each_table_and_notifies_once(self):
        """Check: dumps each table and notifies once."""
        self.tables(("db", "table"), ("other", "t2"))
        self.run_backup()
        with gzip.open(self.dump_path(), "rt") as f:
            self.assertIn("data of db.table", f.read())
        self.assertTrue(os.path.exists(self.dump_path(database="other", table="t2")))
        self.assertEqual(self.titles(), [":o: Backup complete!"])
        self.assertIn("Table count: 2", self.notify.call_args.args[3])

    def test_password_file_is_private_and_removed(self):
        """Check: password file is private and removed."""
        self.run_backup()
        self.assertEqual(read(self.calls), "db.table 600\n")
        self.assertFalse(os.path.exists(self.path("DB", TODAY, "conf")))
        self.assertNotIn("db-secret", read(os.path.join(self.config.LOG_DIR, "DB", TODAY + ".log")))

    def test_ignores_match_by_substring(self):
        """Check: ignores match by substring."""
        self.config.DB_IGNORES = ["mysql"]
        self.config.DB_TABLE_IGNORES = ["cache"]
        self.tables(("mysql_backup", "user"), ("sql", "page_cache_v2"), ("sql", "kept"))
        self.run_backup()
        self.assertEqual(self.dumped(), ["sql.kept"])

    def test_unchanged_dump_is_not_kept(self):
        """Check: unchanged dump is not kept."""
        self.old_dump(days_ago(1), "data of db.table")
        self.run_backup()
        self.assertFalse(os.path.exists(self.dump_path()))

    def test_changed_dump_is_kept(self):
        """Check: changed dump is kept."""
        self.old_dump(days_ago(1), "previous data")
        self.run_backup()
        self.assertTrue(os.path.exists(self.dump_path()))

    def test_only_the_dump_completed_line_is_ignored_in_the_comparison(self):
        """Check: only the dump completed line is ignored in the comparison."""
        self.fake_executable("mysqldump", 'echo "row: -- Dump completed B"')
        self.old_dump(days_ago(1), "row: -- Dump completed A")
        self.run_backup()
        self.assertTrue(os.path.exists(self.dump_path()))

    def test_compares_with_newest_earlier_dump_of_the_same_table(self):
        """Check: compares with newest earlier dump of the same table."""
        self.old_dump(days_ago(3), "older data")
        self.old_dump(days_ago(2), "data of db.table")
        os.makedirs(self.path("DB", days_ago(1), "db"))  # the table was skipped that day
        self.run_backup()
        self.assertFalse(os.path.exists(self.dump_path()))

    def test_comparison_failure_keeps_the_dump(self):
        """Check: comparison failure keeps the dump."""
        self.old_dump(days_ago(1), "data of db.table")
        self.fake_executable("zdiff", "exit 2")
        self.run_backup()
        self.assertTrue(os.path.exists(self.dump_path()))

    def test_mysqldump_failure_is_reported_and_keeps_old_dump(self):
        """Check: mysqldump failure is reported and keeps old dump."""
        self.tables(("db", "broken"), ("db", "table"))
        old = self.old_dump(EXPIRED, "old", table="broken")
        self.run_failing_backup()
        self.notify.assert_called_once_with(
            self.config, ":x: Backup failed.", 0xFF0000, "mysqldump command failed. (db-broken)")
        self.assertFalse(os.path.exists(self.dump_path(table="broken")))
        self.assertTrue(os.path.exists(self.dump_path()), "remaining tables are still dumped")
        self.assertFalse(os.path.exists(self.path("DB", TODAY, "conf")))
        self.assertTrue(os.path.exists(old))

    def test_cleanup_is_skipped_after_a_failure(self):
        """Check: cleanup is skipped after a failure."""
        # superseded and expired, so a cleanup would delete it
        superseded = self.old_dump(EXPIRED, "old")
        self.old_dump(days_ago(1), "newer")
        self.tables(("db", "broken"))
        self.run_failing_backup()
        self.assertTrue(os.path.exists(superseded))

    def test_connection_failures_are_reported(self):
        """Check: connection failures are reported."""
        def error():
            """Make the connection raise."""
            self.connect.side_effect = MySQLError("refused")

        def not_open():
            """Return a connection that is not open."""
            self.connect.side_effect = None
            self.connection.open = False

        for name, arrange, reason in (("error", error, "Database operation failed."),
                                      ("not open", not_open, "Failed to connect to the database.")):
            with self.subTest(name):
                self.notify.reset_mock()
                arrange()
                self.run_failing_backup()
                self.notify.assert_called_once_with(self.config, ":x: Backup failed.", 0xFF0000, reason)

    def test_disabled_does_nothing(self):
        """Check: disabled does nothing."""
        self.config.DB_ENABLE = False
        self.run_backup()
        self.connect.assert_not_called()
        self.notify.assert_not_called()


if __name__ == "__main__":
    unittest.main()
