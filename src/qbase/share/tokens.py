"""Port of node-reference:server/src/share/tokens.ts: random URL-safe tokens and the hash that is what the database keeps of one."""

from __future__ import annotations

import base64
import hashlib
import re
import secrets


def generate_token() -> str:
    """128 bits of randomness, URL-safe (22 base64url characters)."""
    return base64.urlsafe_b64encode(secrets.token_bytes(16)).rstrip(b"=").decode()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{22}")


def is_well_formed_token(token: str) -> bool:
    """Cheap shape check so junk never reaches the database."""
    return _TOKEN_RE.fullmatch(token) is not None
