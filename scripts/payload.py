"""Derive the same side-by-side SD path in the guest init and host tools."""

import hashlib
import re


def carrier_name(digest):
    if not re.fullmatch(r"[a-f0-9]{64}", digest):
        raise ValueError("Expected a SHA-256 digest")
    return f"debian12-{digest[:16]}.sqfs"


def name_for(blob):
    return carrier_name(hashlib.sha256(blob).hexdigest())
