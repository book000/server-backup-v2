import os
import unittest
from types import SimpleNamespace
from unittest import mock

from helpers import TempDirTestCase, require_tools, write
from src import byte_format, get_directory_size, notify


class ByteFormatTest(unittest.TestCase):
    """Tests of common (ByteFormatTest)."""
    def test_units(self):
        """Check: units."""
        for size, expected in ((0, "0B"), (1023, "1023B"), (1024, "1KB"), (1536, "1KB"), (1024 ** 3, "1GB")):
            self.assertEqual(byte_format(size), expected)
        self.assertEqual(byte_format(1536, 2), "1.5KB")


class NotifyTest(unittest.TestCase):
    """Tests of common (NotifyTest)."""
    def send(self, footer, *args):
        """
        Call ``notify`` with a mocked HTTP request.

        Args:
            footer (str): Configured footer
            *args: Arguments of ``notify``

        Returns:
            mock.call: The request
        """
        config = SimpleNamespace(DISCORD_TOKEN="token", DISCORD_CHANNEL="123", DISCORD_FOOTER=footer)
        with mock.patch("src.requests.post") as post:
            notify(config, *args)
        post.assert_called_once()
        return post.call_args

    def test_request_and_embed(self):
        """Check: request and embed."""
        call = self.send("foot", "title", 0xFF0000, "why")
        self.assertEqual(call.args[0], "https://discord.com/api/channels/123/messages")
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bot token")
        self.assertEqual(call.kwargs["json"]["embed"], {
            "title": "title", "color": 0xFF0000, "description": "why", "footer": {"text": "foot"}})

    def test_optional_fields_are_omitted(self):
        """Check: optional fields are omitted."""
        call = self.send(None, "title", 1)
        self.assertEqual(call.kwargs["json"]["embed"], {"title": "title", "color": 1})


@require_tools("du", "awk")
class DirectorySizeTest(TempDirTestCase):
    """Tests of common (DirectorySizeTest)."""
    def test_existing_and_missing_directory(self):
        """Check: existing and missing directory."""
        write(os.path.join(self.root, "data", "f"), "x" * 100000)
        self.assertGreaterEqual(get_directory_size(os.path.join(self.root, "data")), 100000)
        self.assertEqual(get_directory_size(os.path.join(self.root, "missing")), -1)


if __name__ == "__main__":
    unittest.main()
