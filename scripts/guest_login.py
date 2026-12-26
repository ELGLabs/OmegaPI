# SPDX-License-Identifier: GPL-2.0-only
"""Drive the normal login prompts of a disposable, offline Debian guest."""

import secrets


def login(expect, send, *, first=True, password=None):
    """Only use with a QEMU pipe. Neither prompt responses nor the new password are logged."""
    if password is None:
        if not first:
            raise ValueError("The previous guest password is required")
        password = secrets.token_hex(18).encode()
    expect(b"omegapi login: ")
    send(b"root")
    expect(b"Password: ")
    send(b"onioneer" if first else password)
    if first:
        expect(b"Current password: ")
        send(b"onioneer")
        expect(b"New password: ")
        send(password)
        expect(b"Retype new password: ")
        send(password)
    expect(b"root@omegapi:~# ")
    return password
