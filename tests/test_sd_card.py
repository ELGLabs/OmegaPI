import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sd_card as sd


class CardTests(unittest.TestCase):
    def test_mbr_layout(self):
        table = sd.partition_table([sd.BOOT_BYTES, sd.ROOT_BYTES])
        self.assertEqual(len(table), 512)
        self.assertEqual(table[510:], b"\x55\xaa")
        for offset, start, blocks in [(446, 8192, 262144), (462, 270336, 3145728)]:
            self.assertEqual(table[offset + 4], 0x83)
            self.assertEqual(struct.unpack_from("<II", table, offset + 8), (start, blocks))
        self.assertEqual(table[478:510], bytes(32))
        self.assertEqual(sd.partition_table([sd.BOOT_BYTES])[462:510], bytes(48))

    def test_refuse_invalid_layout(self):
        for sizes in ([], [0], [-512], [511], [512, 512, 512], [1 << 41]):
            with self.subTest(sizes=sizes), self.assertRaises(ValueError):
                sd.partition_table(sizes)

    def test_new_files_only_and_sparse_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, target = (Path(tmp) / name for name in ("a", "b", "card"))
            a.write_bytes(b"X" * 512)
            b.write_bytes(bytes(sd.MIB))
            sd.write_card(target, [a, b])
            self.assertEqual(target.stat().st_size, sd.START + 512 + sd.MIB)
            with target.open("rb") as image:
                image.seek(sd.START)
                self.assertEqual(image.read(), a.read_bytes() + b.read_bytes())
            with self.assertRaises(FileExistsError):
                sd.write_card(target, [a])
            link = Path(tmp) / "symlink"
            link.symlink_to(a)
            with self.assertRaises(FileExistsError):
                sd.write_card(link, [b])
            self.assertEqual(a.read_bytes(), b"X" * 512)

    def test_reject_usb_and_wrong_uuid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            selector = Path(tmp) / "selector"
            with root.open("xb") as f:
                f.truncate(sd.ROOT_BYTES)
                f.seek(1024 + 56)
                f.write(b"\x53\xef")
                f.seek(1024 + 104)
                f.write(bytes.fromhex("ab" * 16))
            for content in ("USB abababab-abab-abab-abab-abababababab\n",
                            "SD2 aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa\n"):
                selector.write_text(content)
                with self.assertRaisesRegex(ValueError, "SD2 selector"):
                    sd.check_root(root, selector, "root.sqfs")
