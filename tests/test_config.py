import copy
import json
import os
import unittest
from unittest import mock

from helpers import TempDirTestCase, write
from src.config import Config


class ConfigTest(TempDirTestCase):
    """Tests of config (ConfigTest)."""
    def setUp(self):
        """Prepare the fixtures."""
        super().setUp()
        self.data = {
            "name": "host1",
            "discord": {"token": "t", "channel": "c", "footer": "f"},
            "dir": {"backup": os.path.join(self.root, "backup"), "logs": os.path.join(self.root, "logs")},
            "db": {"enable": True, "hostname": "h", "port": "3306", "username": "u", "password": "p"},
            "full": {"enable": True, "hostname": "h", "port": "22", "username": "u",
                     "identity": "/id", "passphrase": "s"},
        }

    def load(self, data):
        """
        Load a config from a dict.

        Args:
            data (dict): Config content

        Returns:
            Config: Loaded config
        """
        return Config(write(os.path.join(self.root, "config.json"), json.dumps(data)))

    def without(self, key):
        """
        Copy the config without one key.

        Args:
            key (str): Dot-separated key path

        Returns:
            dict: Config content
        """
        data = copy.deepcopy(self.data)
        *parents, leaf = key.split(".")
        node = data
        for parent in parents:
            node = node[parent]
        del node[leaf]
        return data

    def assert_rejected(self, data):
        """
        Assert that loading exits with status 1.

        Args:
            data (dict): Config content
        """
        with self.assertRaises(SystemExit) as cm:
            self.load(data)
        self.assertEqual(cm.exception.code, 1)

    def test_values_and_defaults(self):
        """Check: values and defaults."""
        config = self.load(self.data)
        self.assertEqual((config.DB_PORT, config.FULL_PORT), (3306, 22))
        self.assertEqual((config.DB_KEEP_DAYS, config.FULL_KEEP_DAYS), (30, 30))
        self.assertEqual((config.DB_IGNORES, config.DB_TABLE_IGNORES, config.FULL_IGNORES), ([], [], []))
        self.assertEqual(config.FULL_HOST_KEY_CHECKING, "accept-new")
        self.assertEqual(config.FULL_FROM, "/")

    def test_configured_optional_values_are_read(self):
        """Check: configured optional values replace the defaults."""
        self.data["db"].update(keep_days=3, ignores={"db": ["a"], "table": ["b"]})
        self.data["full"].update(keep_days="4", ignores=["c"])
        self.data["full"]["from"] = "/srv"
        config = self.load(self.data)
        self.assertEqual((config.DB_KEEP_DAYS, config.FULL_KEEP_DAYS), (3, 4))
        self.assertEqual((config.DB_IGNORES, config.DB_TABLE_IGNORES, config.FULL_IGNORES), (["a"], ["b"], ["c"]))
        self.assertEqual(config.FULL_FROM, "/srv")
        self.assertEqual(config.DISCORD_FOOTER, "f")

    def test_missing_required_key_exits(self):
        """Check: missing required key exits."""
        for key in ("name", "discord.token", "discord.channel", "discord.footer",
                    "db.hostname", "db.port", "db.username", "db.password",
                    "full.hostname", "full.port", "full.username", "full.identity", "full.passphrase"):
            with self.subTest(key=key):
                self.assert_rejected(self.without(key))

    def test_invalid_name_exits(self):
        """Check: invalid name exits."""
        for name in ("", "a b", "a/b"):
            with self.subTest(name=name):
                self.assert_rejected({**self.data, "name": name})

    def test_host_key_checking_allowlist(self):
        """Check: host key checking allowlist."""
        for value in ("accept-new", "yes", "no"):
            self.data["full"]["host_key_checking"] = value
            self.assertEqual(self.load(self.data).FULL_HOST_KEY_CHECKING, value)
        self.data["full"]["host_key_checking"] = "no; id"
        self.assert_rejected(self.data)

    def test_disabled_sections_are_not_read(self):
        """Check: disabled sections are not read."""
        self.data["db"] = {"enable": False}
        del self.data["full"]
        config = self.load(self.data)
        self.assertFalse(config.DB_ENABLE)
        self.assertFalse(config.FULL_ENABLE)
        self.assertIsNone(config.DB_PASSWORD)
        self.assertIsNone(config.FULL_PASSPHRASE)

    def test_directories_are_created_and_made_absolute(self):
        """Check: directories are created and made absolute."""
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.data["dir"] = {"backup": "rel-backup", "logs": "rel-logs"}
        config = self.load(self.data)
        for path, name in ((config.BACKUP_DIR, "rel-backup"), (config.LOG_DIR, "rel-logs")):
            self.assertTrue(os.path.isabs(path))
            self.assertTrue(os.path.samefile(path, os.path.join(self.root, name)))

    def test_default_directories_use_the_name(self):
        """Check: default directories use the name."""
        del self.data["dir"]
        with mock.patch("src.config.os.makedirs"):
            config = self.load(self.data)
        self.assertEqual(config.BACKUP_DIR, "/data/backups/host1/")
        self.assertEqual(config.LOG_DIR, "/data/logs/host1/")


if __name__ == "__main__":
    unittest.main()
