# SPDX-License-Identifier: GPL-2.0-only
"""Debian settings commands on isolated local fixtures."""

import io
import tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import onion


class SettingsTests(unittest.TestCase):
    def test_hostname_and_local_resolution(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(onion.socket, "gethostname", return_value="old"),
            patch.object(onion.socket, "sethostname", create=True) as change,
            patch.object(onion, "ETC", Path(tmp)),
        ):
            name = Path(tmp) / "hostname"
            hosts = Path(tmp) / "hosts"
            name.write_text("old\n")
            hosts.write_text(
                "127.0.0.1 localhost\n127.0.1.1 old alias # saved\n::1 localhost\n"
            )
            for invalid in ("", "-no", "no-", "with space", "0" * 64, ".local"):
                with self.assertRaises(ValueError):
                    onion.configure_hostname(invalid)
            change.assert_not_called()
            onion.configure_hostname("Omega-Test")
            change.assert_called_once_with(b"Omega-Test")
            self.assertEqual(name.read_text(), "Omega-Test\n")
            self.assertEqual(
                hosts.read_text(),
                "127.0.0.1 localhost\n127.0.1.1 Omega-Test alias # saved\n::1 localhost\n",
            )

    def test_release_check_uses_numeric_versions(self):
        for tag, expect in [("v0.4.9", False), ("v0.5.0", False), ("v0.10.2", True)]:
            with (
                patch("onion.VERSION", "0.5.0"),
                patch.object(
                    onion.urllib.request,
                    "urlopen",
                    return_value=io.BytesIO(('{"tag_name":"' + tag + '"}').encode()),
                ),
            ):
                info = onion.release_info()
                self.assertEqual(info["update"], expect)
                self.assertTrue(info["url"].endswith("/" + tag))
        for invalid in (b"[]", b"{}", b'{"tag_name":"nightly"}', b"a" * 262145):
            with (
                patch.object(
                    onion.urllib.request, "urlopen", return_value=io.BytesIO(invalid)
                ),
                self.assertRaises(ValueError),
            ):
                onion.release_info()
