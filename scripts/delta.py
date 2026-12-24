"""Locate only byte-identical ranges in a previous local SquashFS."""

import base64
import binascii

from payload import name_for

BLOCK = 6144


class Delta:
    """Prefer sequential hits. Re-sync after a compressed block shifts."""

    def __init__(self, base):
        if len(base) > 64 * 1024**2 or not base.startswith(b"hsqs"):
            raise ValueError("Expected a previous OmegaPI SquashFS")
        self.base = base
        self.name = name_for(base)
        self.offset = 0
        self.copied = 0

    def find(self, pos, data):
        # Changes to a few Debian files shift the rest of the compressed
        # image. Bound the search to keep dissimilar builds responsive.
        guess = pos + self.offset
        if guess < 0 or not self.base.startswith(data, guess):
            guess = self.base.find(data, max(0, guess - 524288), max(0, guess + 524288))
            if guess < 0:
                return None
        self.offset = guess - pos
        self.copied += len(data)
        return guess


def record(pos, block, delta=None):
    if pos < 0 or pos % BLOCK or not 0 < len(block) <= BLOCK:
        raise ValueError("Unaligned or invalid block")
    source = delta.find(pos, block) if delta is not None else None
    header = f"{pos:08x}{binascii.crc32(block):08x}".encode("ascii")
    body = (
        base64.b64encode(block) if source is None else f"@{source:08x}".encode("ascii")
    )
    return header + body + b"\n"
