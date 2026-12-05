"""Sortable, prefixed identifiers such as ``req_01J...`` (api-spec §3 response headers)."""

from __future__ import annotations

import os
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32, as in ULID


def _b32(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        value, rem = divmod(value, 32)
        out.append(_ALPHABET[rem])
    return "".join(reversed(out))


def ulid() -> str:
    """26-char ULID: 48-bit millisecond timestamp + 80 random bits, lexicographically sortable."""
    ms = time.time_ns() // 1_000_000
    rand = int.from_bytes(os.urandom(10), "big")
    return _b32(ms, 10) + _b32(rand, 16)


def new_id(prefix: str) -> str:
    return f"{prefix}_{ulid()}"
