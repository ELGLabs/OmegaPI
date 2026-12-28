# SPDX-License-Identifier: GPL-2.0-only
"""Inspect console bundles and the update request without using a network."""

import argparse
import contextlib
import hashlib
import io
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import console_update as update


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.options = ["--folder", temp.name]
        self.sums = self.folder / "SHA256SUMS"
        self.bundle = self.folder / update.ARCHIVE

    def make(self, extra=None, restore=True):
        with tarfile.open(self.bundle, "w:xz") as archive:
            for sub in (
                "",
                "/files",
                "/packages",
                "/files/usr",
                "/files/usr/local",
                "/files/usr/local/sbin",
            ):
                item = tarfile.TarInfo("OmegaPI-console" + sub)
                item.type = tarfile.DIRTYPE
                archive.addfile(item)
            for name in ("install.py", "SHA256SUMS", "console-0.6.0.sha256"):
                if not restore and name.startswith("console-"):
                    continue
                archive.addfile(tarfile.TarInfo("OmegaPI-console/" + name))
            link = tarfile.TarInfo("OmegaPI-console/files/usr/local/sbin/gpioIrq")
            link.type, link.linkname = tarfile.SYMTYPE, "omega"
            archive.addfile(link)
            if extra:
                archive.addfile(extra)
        data = self.bundle.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        self.sums.write_text(digest + "  " + update.ARCHIVE + "\n")
        return data, digest

    def test_check_and_cancellation_stay_offline(self):
        self.make()
        with (
            patch.object(update.subprocess, "run") as run,
            patch("builtins.input", return_value=""),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            for arg in ([], ["--check"], ["--install"], ["--rollback", "--vi"]):
                update.main(self.options + arg)
            self.make(restore=False)
            with self.assertRaisesRegex(ValueError, "update bundle"):
                update.main(self.options + ["--rollback"])
        run.assert_not_called()

    def test_only_verified_bytes_are_sent_without_accepting_a_new_host(self):
        data, digest = self.make()
        with (
            patch.object(update.subprocess, "run") as run,
            patch("builtins.input", return_value="UPDATE"),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            run.return_value = subprocess.CompletedProcess(
                [], 0, b"OMEGAPI-CONSOLE-INSTALLED\n"
            )
            update.main(self.options + ["--install", "--address", "192.168.9.1"])
            argv = run.call_args.args[0]
            self.assertIn("StrictHostKeyChecking=yes", argv)
            self.assertEqual(argv[-2], "root@192.168.9.1")
            self.assertEqual(run.call_args.kwargs["input"], data)
            self.assertIn(digest, argv[-1])
            self.assertLess(argv[-1].index("sha256sum"), argv[-1].index("tar -xJf"))
            self.assertIn("install.py --check\npython3", argv[-1])
            self.assertNotIn("--rollback", argv[-1])
            run.return_value = subprocess.CompletedProcess(
                [], 0, b"OMEGAPI-CONSOLE-CHECK-OK\n"
            )
            update.main(self.options + ["--preview"])
            self.assertEqual(run.call_args.args[0][-1].count("install.py"), 1)
            with self.assertRaisesRegex(RuntimeError, "not confirmed"):
                update.main(self.options + ["--install"])

    def test_corrupt_files_or_unexpected_locations_never_reach_ssh(self):
        with patch.object(update.subprocess, "run") as run:
            for name in (
                "../install.py",
                "OmegaPI-console/../x",
                "OmegaPI-console/install.py",
                "/root/extra",
                "OmegaPI-console/files/bad\nfile",
            ):
                self.make(tarfile.TarInfo(name))
                with self.assertRaises(ValueError):
                    update.main(self.options + ["--preview"])
            for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
                bad = tarfile.TarInfo("OmegaPI-console/files/usr/local/sbin/other")
                bad.type, bad.linkname = kind, "../../../../etc/shadow"
                self.make(bad)
                with self.assertRaises(ValueError):
                    update.verified(self.folder)
            self.make()
            self.sums.write_text(self.sums.read_text() * 2)
            with self.assertRaises(ValueError):
                update.main(self.options + ["--preview"])
            self.make()
            self.bundle.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                update.main(self.options + ["--preview"])
            run.assert_not_called()

    def test_restrict_addresses_and_check_remote_syntax(self):
        for address in ("192.168.0.1", "192.168.255.1", "192.168.9.1"):
            self.assertEqual(update.address(address), address)
        for address in ("192.168.256.1", "192.168.4.2", "-p22", "host", "192.168.04.1"):
            with self.assertRaises(argparse.ArgumentTypeError):
                update.address(address)
        script = update.remote_script("a" * 64, False, True)
        self.assertIn("install.py --rollback --check\npython3", script)
        subprocess.run(["/bin/sh", "-n"], input=script, check=True, text=True)
        with self.assertRaises(ValueError):
            update.remote_script("unknown", False, True)
