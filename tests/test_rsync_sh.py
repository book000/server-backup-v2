"""Runs ``src/rsync.sh`` with real ``rsync`` and ``expect``; ``ssh`` and ``sudo`` are faked."""
import os
import stat
import subprocess
import unittest

from helpers import ROOT, TempDirTestCase, read, require_tools, write

# Brackets and spaces break if the value is ever substituted into the expect script.
PASSPHRASE = "a[b] c"


@require_tools("rsync", "expect")
class RsyncScriptTest(TempDirTestCase):
    """Tests of rsync sh (RsyncScriptTest)."""
    def setUp(self):
        """Prepare the fixtures."""
        super().setUp()
        self.ssh_args = os.path.join(self.root, "ssh_args")
        self.source = os.path.join(self.root, "source")
        self.output = os.path.join(self.root, "output")
        self.identity = write(os.path.join(self.root, "id"), "key")
        os.chmod(self.identity, 0o644)
        os.makedirs(self.source)
        write(os.path.join(self.output, "ignores"), "*.tmp")
        # The prompt goes through the terminal: stdin and stdout carry the rsync protocol.
        self.fake_executable("ssh", (
            'echo "$@" >> "{0}"\n'
            'printf "Enter passphrase for key: " > /dev/tty\n'
            'read -r answer < /dev/tty\n'
            '[ "$answer" = "{1}" ] || exit 255\n'
            'while [ "${{1#-}}" != "$1" ]; do shift 2; done\n'
            'shift\n'
            'exec sh -c "$*"'
        ).format(self.ssh_args, PASSPHRASE))
        self.fake_executable("sudo", 'exec "$@"')

    def run_script(self, *extra, diff="diff1", passphrase=PASSPHRASE):
        """
        Run ``rsync.sh``.

        Args:
            *extra (str): Additional options
            diff (str): Diff directory name
            passphrase (str): ``SSH_PASSPHRASE``, or None to unset it

        Returns:
            subprocess.CompletedProcess: Result
        """
        env = {k: v for k, v in os.environ.items() if k != "SSH_PASSPHRASE"}
        if passphrase is not None:
            env["SSH_PASSPHRASE"] = passphrase
        return subprocess.run(
            ["./rsync.sh", "-h", "host", "-r", "2222", "-u", "user", "-i", self.identity,
             "-f", self.source + "/", "-o", self.output, "-n", diff, *extra],
            cwd=os.path.join(ROOT, "src"), env=env, capture_output=True, text=True, timeout=60)

    def latest(self, name):
        """
        Build a path in the mirror.

        Args:
            name (str): File name

        Returns:
            str: Path under ``latest``
        """
        return os.path.join(self.output, "latest", name)

    def test_mirrors_and_moves_old_versions_to_the_diff_directory(self):
        """Check: mirrors and moves old versions to the diff directory."""
        write(os.path.join(self.source, "changed"), "v1")
        write(os.path.join(self.source, "deleted"), "gone")
        write(os.path.join(self.source, "skip.tmp"), "x")
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(read(self.latest("changed")), "v1")
        self.assertFalse(os.path.exists(self.latest("skip.tmp")))

        write(os.path.join(self.source, "changed"), "version 2")
        os.remove(os.path.join(self.source, "deleted"))
        result = self.run_script(diff="diff2")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(read(self.latest("changed")), "version 2")
        self.assertFalse(os.path.exists(self.latest("deleted")))
        self.assertEqual(read(os.path.join(self.output, "diff2", "changed")), "v1")
        self.assertEqual(read(os.path.join(self.output, "diff2", "deleted")), "gone")

    def test_ssh_options_and_identity_permissions(self):
        """Check: ssh options and identity permissions."""
        self.run_script()
        args = read(self.ssh_args)
        self.assertIn("StrictHostKeyChecking=accept-new", args)
        self.assertIn("UserKnownHostsFile={0}/known_hosts".format(self.output), args)
        self.assertIn("-p 2222 -i " + self.identity, args)
        self.assertEqual(stat.S_IMODE(os.stat(self.identity).st_mode), 0o600)

    def test_host_key_checking_option_is_passed(self):
        """Check: host key checking option is passed."""
        self.run_script("-k", "yes")
        self.assertIn("StrictHostKeyChecking=yes", read(self.ssh_args))

    def test_remote_failure_is_propagated(self):
        """Check: remote failure is propagated."""
        self.assertNotEqual(self.run_script(passphrase="wrong").returncode, 0)
        self.source = os.path.join(self.root, "missing")
        self.assertEqual(self.run_script().returncode, 23)

    def test_invalid_input_is_rejected_before_connecting(self):
        """Check: invalid input is rejected before connecting."""
        self.assertEqual(self.run_script("-k", "off").returncode, 1)
        result = self.run_script(passphrase=None)
        self.assertEqual(result.returncode, 1)
        self.assertIn("SSH_PASSPHRASE is not set", result.stderr)
        self.assertFalse(os.path.exists(self.ssh_args))


if __name__ == "__main__":
    unittest.main()
