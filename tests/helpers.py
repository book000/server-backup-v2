"""Shared fixtures for the test suite."""
import glob
import os
import shlex
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

from src import __main__ as backup

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = datetime.now().strftime("%Y-%m-%d")
EXPIRED = "2000-01-01"


def days_ago(days):
    """
    Args:
        days (int): Number of days before today

    Returns:
        str: That date as ``YYYY-MM-DD``
    """
    return (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")


def require_tools(*names):
    """
    Skip when an external tool is missing, or fail if ``REQUIRE_ALL_TOOLS=1``.

    Args:
        *names (str): Executable names

    Returns:
        Callable: ``unittest`` skip decorator
    """
    missing = [name for name in names if shutil.which(name) is None]
    if missing and os.environ.get("REQUIRE_ALL_TOOLS") == "1":
        raise RuntimeError("missing required tools: " + ", ".join(missing))
    return unittest.skipIf(bool(missing), "missing tools: " + ", ".join(missing))


def read(path):
    """
    Args:
        path (str): File path

    Returns:
        str: File content
    """
    with open(path) as f:
        return f.read()


def write(path, content=""):
    """
    Write a file, creating its parent directories.

    Args:
        path (str): File path
        content (str | bytes): File content

    Returns:
        str: ``path``
    """
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(content, bytes) else "w") as f:
        f.write(content)
    return path


class TempDirTestCase(unittest.TestCase):
    """
    Test case with a temporary directory and fake executables on ``PATH``.
    """

    def setUp(self):
        """Create the temporary directory and prepend its ``bin`` to ``PATH``."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.bin_dir = os.path.join(self.root, "bin")
        os.makedirs(self.bin_dir)
        path = mock.patch.dict(os.environ, {"PATH": self.bin_dir + os.pathsep + os.environ["PATH"]})
        path.start()
        self.addCleanup(path.stop)

    def fake_executable(self, name, body):
        """
        Create a shell script that shadows a command.

        Args:
            name (str): Command name
            body (str): Shell script body
        """
        path = write(os.path.join(self.bin_dir, name), "#!/bin/sh\n" + body + "\n")
        os.chmod(path, 0o755)
        # A noexec temp directory would silently fall through to the real command.
        self.assertEqual(shutil.which(name), path)


class BackupTestCase(TempDirTestCase):
    """
    Test case for the backup jobs, with a config and a mocked ``notify``.
    """

    def setUp(self):
        """Build the config and mock the notification."""
        super().setUp()
        notify = mock.patch.object(backup, "notify")
        self.notify = notify.start()
        self.addCleanup(notify.stop)
        self.config = SimpleNamespace(
            BACKUP_DIR=os.path.join(self.root, "backup"),
            LOG_DIR=os.path.join(self.root, "logs"),
            DB_ENABLE=True, DB_HOSTNAME="db.example", DB_PORT=3306, DB_USERNAME="dbuser",
            DB_PASSWORD="db-secret", DB_IGNORES=[], DB_TABLE_IGNORES=[], DB_KEEP_DAYS=7,
            FULL_ENABLE=True, FULL_IGNORES=[], FULL_KEEP_DAYS=7, FULL_IDENTITY="/keys/id",
            FULL_HOSTNAME="host", FULL_PORT=2222, FULL_USERNAME="user",
            FULL_HOST_KEY_CHECKING="yes", FULL_FROM="/source", FULL_PASSPHRASE="ssh-secret",
        )

    def path(self, *parts):
        """
        Args:
            *parts (str): Path below the backup directory

        Returns:
            str: Absolute path
        """
        return os.path.join(self.config.BACKUP_DIR, *parts)

    def titles(self):
        """
        Returns:
            list: Titles of the sent notifications
        """
        return [call.args[1] for call in self.notify.call_args_list]


class FullBackupTestCase(BackupTestCase):
    """
    Test case for ``FullBackup`` with ``rsync.sh`` replaced and ``tar`` real.
    """

    def setUp(self):
        """Replace the ``rsync.sh`` call."""
        super().setUp()
        self.rsync_calls = []
        self.rsync_status = 0
        self.on_rsync = lambda diff: None
        real_run_pipeline = backup.run_pipeline

        def run(command, **kwargs):
            """
            Replace ``rsync.sh`` and pass other commands through.

            Args:
                command (str): Shell command
                **kwargs: Passed to ``run_pipeline``

            Returns:
                subprocess.CompletedProcess: Result
            """
            if "rsync.sh" not in command:
                return real_run_pipeline(command, **kwargs)
            self.assertTrue(command.startswith("./rsync.sh "), command)
            self.assertEqual(kwargs["cwd"], os.path.join(ROOT, "src"))
            args = shlex.split(command)
            os.makedirs(self.path("FULL", "latest"), exist_ok=True)
            self.rsync_calls.append((command, kwargs))
            self.on_rsync(self.path("FULL", args[args.index("-n") + 1]))
            # Only the script is replaced, so the real pipeline decides the status.
            self.fake_executable("fake-rsync", "exit {0}".format(self.rsync_status))
            return real_run_pipeline(command.replace("./rsync.sh", "fake-rsync", 1), **kwargs)

        patch = mock.patch.object(backup, "run_pipeline", side_effect=run)
        patch.start()
        self.addCleanup(patch.stop)

    def run_backup(self):
        """Run the full backup."""
        backup.FullBackup().process(self.config)

    def run_failing_backup(self):
        """Run the full backup and expect exit status 1."""
        with self.assertRaises(SystemExit) as cm:
            self.run_backup()
        self.assertEqual(cm.exception.code, 1)

    def archives(self):
        """
        Returns:
            list: Paths of the archives in ``FULL``
        """
        return sorted(glob.glob(self.path("FULL", "*.tar.gz")))
