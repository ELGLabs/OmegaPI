# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the console update on an isolated directory, without root."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

source = Path(__file__).resolve().parents[1] / "scripts" / "install-console.py"
spec = importlib.util.spec_from_file_location("install_console", source)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class ConsoleUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.target, self.bundle = base / "root", base / "update"
        self.web = installer.LIB / "server.py"
        self.link = Path("usr/local/sbin/wifi")
        self.unchanged = Path("usr/local/sbin/wifisetup")
        self.files = [self.web, self.link, self.unchanged, installer.HW]
        self.old = {}
        for root in (self.target, self.bundle / "files"):
            previous = root == self.target
            for rel in self.files:
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if rel == self.link:
                    dst.symlink_to("wifisetup")
                    continue
                dst.write_bytes(b"old" if previous or rel == self.unchanged else b"new")
                if rel == installer.HW:
                    dst.chmod(0o755)
                if previous:
                    self.old[rel] = installer.digest(dst)
        (self.bundle / "console-0.4.0.sha256").write_text(
            "".join(f"{sha}  {rel}\n" for rel, sha in self.old.items())
        )
        backups = patch.object(installer, "BACKUPS", base / "backups")
        backups.start()
        self.addCleanup(backups.stop)
        self.addCleanup(os.umask, os.umask(0o022))

    def plan(self):
        return installer.existing_install(self.files, self.target, self.bundle)

    def test_revert_changed_files_only(self):
        changes, known = self.plan()
        self.assertEqual(changes, [self.web, installer.HW])
        with patch.object(installer.os, "sync", create=True):
            saved = installer.backup(changes, known, self.target)
        self.assertEqual(saved.stat().st_mode & 0o777, 0o700)
        for rel in changes:
            installer.replace(self.bundle / "files" / rel, self.target / rel)
            self.assertEqual((self.target / rel).read_bytes(), b"new")
        self.assertFalse((saved / self.unchanged).exists())
        self.assertEqual(os.readlink(self.target / self.link), "wifisetup")
        installer.restore(changes, saved, self.target)
        self.assertEqual(self.plan()[0], changes)
        self.assertEqual((self.target / installer.HW).stat().st_mode & 0o777, 0o755)

    def test_refuse_modified_installation(self):
        (self.target / self.unchanged).write_bytes(b"custom")
        with self.assertRaisesRegex(RuntimeError, "modified file"):
            self.plan()

    def test_preserve_modified_ssh_helper(self):
        self.files.append(installer.SSH)
        src = self.bundle / "files" / installer.SSH
        dst = self.target / installer.SSH
        src.write_text("new")
        dst.write_text("original")
        with patch.object(installer, "STOCK_SSH", installer.digest(dst)):
            changes, known = self.plan()
            self.assertIn(installer.SSH, changes)
            self.assertEqual(known[installer.SSH], installer.digest(dst))
            dst.write_text("administrator override")
            with self.assertRaisesRegex(RuntimeError, "modified file"):
                self.plan()

    def test_refuse_redirected_alias(self):
        alias = self.target / self.link
        alias.unlink()
        alias.symlink_to("onion")
        with self.assertRaisesRegex(RuntimeError, "command link"):
            self.plan()

    def test_first_install_preserves_v03(self):
        for rel in self.files[:-1]:
            (self.target / rel).unlink()
        with patch.object(installer, "OLD", self.old[installer.HW]):
            changes, known = self.plan()
        self.assertEqual(changes, self.files)
        self.assertEqual(known, {installer.HW: self.old[installer.HW]})
