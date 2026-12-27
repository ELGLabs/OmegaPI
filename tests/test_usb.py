"""USB data volume tests on a synthetic sysfs tree, with no device I/O."""

import contextlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import omega_usb as usb


class Usb(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        for key in ("STATE", "BLOCK", "MOUNTS", "DEV", "SWAPS", "TARGETS", "DISABLED"):
            ctx = patch.object(usb, key, self.base / key)
            ctx.start()
            self.addCleanup(ctx.stop)
        for path in (usb.STATE, usb.BLOCK, usb.DEV, usb.TARGETS):
            path.mkdir()
        usb.MOUNTS.write_text("21 9 179:2 / / rw,relatime - ext4 /dev/mmcblk0p2 rw\n")
        self.disk = self.base / "devices/usb1/1-1/host0/block/sda"
        self.disk.mkdir(parents=True)
        (self.disk / "dev").write_text("8:0\n")
        for n in (1, 2):
            part = self.disk / f"sda{n}"
            part.mkdir()
            (part / "dev").write_text(f"8:{n}\n")
            (part / "partition").write_text(str(n))
            (usb.BLOCK / part.name).symlink_to(part)
        self.target = usb.TARGETS / "sda1"
        self.dev = usb.DEV / "sda1"
        self.dev.touch()

    def fake_block(self):
        original = Path.lstat

        def lstat(path):
            if path == self.dev:
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=os.makedev(8, 1))
            return original(path)

        return patch.object(Path, "lstat", lstat)

    def test_partition_and_sibling_root(self):
        for name in (
            "sda",
            "sda0",
            "sda1/..",
            "/dev/sda1",
            "mmcblk0p1",
            "loop0",
            "sda001",
        ):
            with self.assertRaises(ValueError):
                usb.partition(name)
        with self.assertRaisesRegex(ValueError, "node"):
            usb.partition("sda1")
        with self.fake_block():
            self.assertEqual(usb.partition("sda1"), (self.dev, "8:1"))
            usb.MOUNTS.write_text("21 9 8:2 / / rw - ext4 /dev/root rw\n")
            with self.assertRaisesRegex(ValueError, "root"):
                usb.partition("sda1")

    def test_reject_busy_and_non_usb(self):
        with self.fake_block():
            usb.SWAPS.write_text(
                "Filename Type Size Used Priority\n"
                + str(self.dev)
                + " partition 1024 0 -2\n"
            )
            with self.assertRaisesRegex(ValueError, "swap"):
                usb.partition("sda1")
            usb.SWAPS.unlink()
            (self.disk / "holders").mkdir()
            (self.disk / "holders/dm-0").touch()
            with self.assertRaisesRegex(ValueError, "stack"):
                usb.partition("sda1")
            dest = self.base / "pci/sda"
            dest.parent.mkdir()
            self.disk.rename(dest)
            (usb.BLOCK / "sda1").unlink()
            (usb.BLOCK / "sda1").symlink_to(dest / "sda1")
            with self.assertRaisesRegex(ValueError, "USB"):
                usb.partition("sda1")

    def test_read_only_and_explicit_write(self):
        for kind in ["vfat", "exfat", "ext4"]:
            flags = set(usb.options(kind, False).split(","))
            self.assertTrue({"ro", "nosuid", "nodev", "noexec"} <= flags)
            self.assertIn("rw", usb.options(kind, True))
            self.assertNotIn("noload", usb.options(kind, True))
        self.assertIn("noload", usb.options("ext4", False))
        with self.assertRaises(ValueError):
            usb.options("swap", False)

    def test_existing_mount_is_never_replaced(self):
        with self.fake_block(), patch.object(usb.subprocess, "check_output") as probe:
            usb.MOUNTS.write_text("1 0 8:1 / /other rw - ext4 /dev/sda1 rw\n")
            usb.operate("sda1", "scan")
            with self.assertRaises(ValueError):
                usb.operate("sda1", "mount")
            with self.assertRaises(ValueError):
                usb.operate("sda1", "unmount")
            probe.assert_not_called()

    def test_mount_then_release_owned_volume(self):
        with (
            self.fake_block(),
            patch.object(usb.subprocess, "check_output", return_value="ext4\n"),
            patch.object(usb.subprocess, "run") as run,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            usb.operate("sda1", "scan")
            run.assert_called_once_with(
                [
                    "mount",
                    "-i",
                    "-t",
                    "ext4",
                    "-o",
                    "ro,nodev,nosuid,noexec,noload",
                    str(self.dev),
                    str(self.target),
                ],
                check=True,
            )
            usb.MOUNTS.write_text(
                f"1 0 8:1 / {self.target} ro,nodev,nosuid,noexec - ext4 /dev/sda1 ro\n"
            )
            usb.operate("sda1", "unmount")
            run.assert_called_with(["umount", "--", str(self.target)], check=True)
            self.assertFalse(self.target.exists())
            self.assertFalse((usb.STATE / "sda1").exists())

    def test_disable_autoscan(self):
        with (
            patch.object(usb, "operate") as op,
            patch.object(usb.os, "geteuid", return_value=0),
        ):
            usb.DISABLED.touch()
            usb.main(["scan", "sda1"])
            op.assert_not_called()
            usb.main(["mount", "sda1", "--write"])
            op.assert_called_once_with("sda1", "mount", True)

    def test_existing_contents_and_redirect(self):
        with (
            self.fake_block(),
            patch.object(usb.subprocess, "run") as run,
            patch.object(usb.subprocess, "check_output", return_value="ext4"),
        ):
            self.target.symlink_to(self.base)
            with self.assertRaises(ValueError):
                usb.operate("sda1", "mount")
            self.target.unlink()
            self.target.mkdir()
            (self.target / "important.txt").touch()
            with self.assertRaises(ValueError):
                usb.operate("sda1", "mount")
            run.assert_not_called()
