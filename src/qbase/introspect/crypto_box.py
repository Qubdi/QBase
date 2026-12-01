"""Port of node-reference:server/src/introspect/crypto-box.ts: AES-256-GCM sealing of what QBase keeps for itself (saved connection
passwords, QAuth refresh tokens, webhook URLs, share tokens), in the formats the Node server wrote.

The key comes from the environment. Saved connection passwords use no purpose; other users of the same secret name one,
so each gets its own key and a value sealed for one never opens for another.

Three formats are read, two are written:
- `v3:salt:iv:tag:data` (written when the caller names a context, normally the id of the row that holds the value): the
  same as v2, with the context authenticated as GCM additional data. A value copied to another row, or another column of
  the same purpose, fails to open there.
- `v2:salt:iv:tag:data` (written without a context; read): the key is derived from the secret with HKDF-SHA256, a fresh
  random salt and the purpose, so no two values share a key. The secret must be random (at least 32 characters, see
  `load_config`), which is what it relies on in place of a slow hash.
- `v1:iv:tag:data` (read only): one key per purpose from scrypt with a fixed salt. Values in it are re-sealed as v2 when
  the server starts."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

TAG_LENGTH = 16
SALT_LENGTH = 16
# salt of the v1 format, which derived one fixed key per purpose
BASE_SALT = "qubdidb-connection-box-v1"

_UNSUPPORTED = "Unsupported encrypted value"
_NOT_BASE64 = re.compile(r"[^A-Za-z0-9+/\-_]")


class CryptoError(Exception):
    pass


def _b64decode(text: str) -> bytes:
    """Node's `Buffer.from(x, 'base64')`: both alphabets, no padding needed, characters outside them skipped."""
    clean = _NOT_BASE64.sub("", text.split("=", 1)[0]).replace("-", "+").replace("_", "/")
    if len(clean) % 4 == 1:
        clean = clean[:-1]
    try:
        return base64.b64decode(clean + "=" * (-len(clean) % 4))
    except binascii.Error as err:
        raise CryptoError(_UNSUPPORTED) from err


def _open(key: bytes, iv: str | None, tag: str | None, data: str | None, aad: bytes | None = None) -> str:
    if not iv or not tag or data is None:
        raise CryptoError(_UNSUPPORTED)
    auth_tag = _b64decode(tag)
    # GCM accepts shorter tags, which are far easier to forge: refuse them
    if len(auth_tag) != TAG_LENGTH:
        raise CryptoError(_UNSUPPORTED)
    iv_bytes = _b64decode(iv)
    if not 8 <= len(iv_bytes) <= 128:
        raise CryptoError(_UNSUPPORTED)
    try:
        return AESGCM(key).decrypt(iv_bytes, _b64decode(data) + auth_tag, aad).decode("utf-8")
    except (InvalidTag, UnicodeDecodeError) as err:
        raise CryptoError("Unsupported state or unable to authenticate data") from err


class CryptoBox:
    def __init__(self, secret: str, purpose: str | None = None) -> None:
        if len(secret) < 16:
            raise ValueError("The encryption key (SECRETS_KEY or CONNECTION_KEY) must be at least 16 characters")
        self._secret = secret
        self._purpose = purpose
        self._v1_key: bytes | None = None

    def _key_v1(self, shared: bool) -> bytes:
        """The key of the v1 format, derived on first use: scrypt is slow."""
        salt = f"{BASE_SALT}:{self._purpose}" if self._purpose and not shared else BASE_SALT
        if shared:
            return hashlib.scrypt(self._secret.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32)
        if self._v1_key is None:
            self._v1_key = hashlib.scrypt(self._secret.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32)
        return self._v1_key

    def _key_v2(self, salt: bytes) -> bytes:
        info = f"qubdidb-box-v2:{self._purpose or ''}".encode()
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(self._secret.encode())

    def _aad(self, context: str) -> bytes:
        """The additional data of a v3 value: the purpose and the caller's context."""
        return f"{self._purpose or ''}\0{context}".encode()

    def encrypt(self, plain: str, context: str | None = None) -> str:
        salt = secrets.token_bytes(SALT_LENGTH)
        iv = secrets.token_bytes(12)
        sealed = AESGCM(self._key_v2(salt)).encrypt(
            iv, plain.encode("utf-8"), None if context is None else self._aad(context)
        )
        data, tag = sealed[:-TAG_LENGTH], sealed[-TAG_LENGTH:]
        parts = ["v2" if context is None else "v3", *(base64.b64encode(p).decode() for p in (salt, iv, tag, data))]
        return ":".join(parts)

    def decrypt(self, payload: str, context: str | None = None) -> str:
        """Opens a value. A v3 value needs the context it was sealed with; v2 and v1 values carry none and ignore it."""
        parts = payload.split(":")
        if parts[0] in ("v2", "v3") and len(parts) == 5:
            version, salt, iv, tag, data = parts
            salt_bytes = _b64decode(salt)
            if len(salt_bytes) != SALT_LENGTH:
                raise CryptoError(_UNSUPPORTED)
            if version == "v3" and context is None:
                raise CryptoError(_UNSUPPORTED)
            aad = self._aad(context) if version == "v3" and context is not None else None
            return _open(self._key_v2(salt_bytes), iv, tag, data, aad)
        if parts[0] == "v1" and len(parts) == 4:
            _, iv, tag, data = parts
            # no fallback to the shared key: values sealed with it are re-sealed at start and `decrypt_legacy_shared`
            # is for that alone
            return _open(self._key_v1(False), iv, tag, data)
        raise CryptoError(_UNSUPPORTED)

    def decrypt_legacy_shared(self, payload: str) -> str:
        """Opens a v1 value sealed with the shared key, from before purposes existed. Only the start-up re-seal calls
        it: everything it opens is written back as v2 under this box's own key."""
        parts = payload.split(":")
        if parts[0] != "v1" or len(parts) != 4:
            raise CryptoError(_UNSUPPORTED)
        _, iv, tag, data = parts
        return _open(self._key_v1(True), iv, tag, data)


def is_sealed(value: str) -> bool:
    """True for a value in a format this box writes or reads (not plain text)."""
    return value.startswith(("v1:", "v2:", "v3:"))


_boxes: dict[tuple[str, str], CryptoBox] = {}


def crypto_box_for(secret: str, purpose: str | None = None) -> CryptoBox:
    """The box for a secret, made once. Opening a v1 value derives its key with scrypt, which is slow, so that key is
    kept on the box: code that opens values per request or per check asks here instead of building a box."""
    key = (purpose or "", secret)
    box = _boxes.get(key)
    if box is None:
        box = _boxes[key] = CryptoBox(secret, purpose)
    return box
