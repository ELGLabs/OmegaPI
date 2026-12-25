"""Check the SPI boundary and cross-release pairing without a board."""

import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import uboot_bundle as ub


def fixture():
    root = b"hsqs" + bytes(4092)
    name = f"OmegaPI-{hashlib.sha256(root).hexdigest()[:16]}-000001".encode()
    data = b"fixture" * 20
    hdr = bytearray(struct.pack(
        ">8I32s", 0x27051956, 0, 0, len(data), 0x80000000,
        0x80100000, zlib.crc32(data), 0x05050203, name,
    ))
    struct.pack_into(">I", hdr, 4, zlib.crc32(hdr))
    return root, bytes(hdr) + data


class BootloaderTests(unittest.TestCase):
    def test_pair_matches_card_builder(self):
        root, kernel = fixture()
        self.assertEqual(ub.pair(root, kernel), (
            f'#define OMEGA_DEFAULT_ID "{ub.sha(root)[:16]}"\n'
            f'#define OMEGA_DEFAULT_SIZE {len(kernel)}U\n'
            f'#define OMEGA_DEFAULT_CRC 0x{zlib.crc32(kernel):08x}U\n'
        ).encode())
        with self.assertRaisesRegex(ValueError, "do not match"):
            ub.pair(root[:-1] + b"1", kernel)
        with self.assertRaisesRegex(ValueError, "CRC"):
            ub.pair(root, kernel[:-1] + b"!")

    def test_spi_capacity_and_erased_padding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            raw = bytes.fromhex("ff00001000000000") + b"OmegaPI: booting Debian from SD"
            raw = raw.ljust(173196, b"\0")
            src = path / "input"
            src.write_bytes(raw)
            ub.pack(src, path)
            result = (path / ub.SPI_FILE).read_bytes()
            self.assertEqual(len(result), 196608)
            self.assertEqual(result[:len(raw)], raw)
            self.assertEqual(result[len(raw):], b"\xff" * (196608 - len(raw)))
            for invalid in (result[:-1], result + b"\xff", result[:-1] + b"\x00",
                            bytes(8) + result[8:]):
                with self.subTest(length=len(invalid)), self.assertRaises(ValueError):
                    ub.validate_spi(invalid, len(raw))
            src.write_bytes(raw.ljust(196612, b"\xff"))
            with self.assertRaises(ValueError):
                ub.pack(src, path)
            self.assertEqual((path / ub.SPI_FILE).read_bytes(), result)

    def test_reject_unexpected_release_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "test.zip"
            with zipfile.ZipFile(zpath, "w") as z:
                for name in ub.FILES | {"SHA256SUMS", "spi-dump.bin"}:
                    z.writestr(name, b"test")
            with self.assertRaisesRegex(ValueError, "ZIP contents"):
                ub.verify(zpath, Path(tmp), Path(tmp))

    def test_reject_inconsistent_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            zpath = Path(tmp) / "test.zip"
            with zipfile.ZipFile(zpath, "w") as z:
                for name in ub.FILES | {"SHA256SUMS"}:
                    z.writestr(name, b"test")
            with self.assertRaisesRegex(ValueError, "checksums"):
                ub.verify(zpath, Path(tmp), Path(tmp))
