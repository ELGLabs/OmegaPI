import binascii
from pathlib import Path

blob = Path("/work/out/debian12-mipsel.sqfs").read_bytes()
assert blob[:4] == b"hsqs"
Path("/work/build/payload.h").write_text(
    f"#define PAYLOAD_SIZE {len(blob)}u\n#define PAYLOAD_CRC 0x{binascii.crc32(blob):08x}u\n"
)
