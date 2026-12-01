"""The few places where JavaScript and Python answer differently on the same text, written out once so the ports of
shared/*.ts read like the TypeScript and the golden vectors (python-server/tests/_spec/vectors) pin the behaviour:
what `trim()` and `\\s` take for whitespace, `toLowerCase`, `String(x)`, the default `sort()` (UTF-16 code units) and
`localeCompare` (ICU root collation, approximated here for the text identifiers are made of)."""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any

# ECMAScript WhiteSpace + LineTerminator: what trim() and \s mean (not Python's str.isspace: \x1c..\x1f are not
# whitespace in JavaScript, U+FEFF is)
WHITESPACE = "".join(
    chr(cp)
    for cp in (
        *range(9, 14),
        0x20,
        0xA0,
        0x1680,
        *range(0x2000, 0x200B),
        0x2028,
        0x2029,
        0x202F,
        0x205F,
        0x3000,
        0xFEFF,
    )
)
WHITESPACE_RUN = re.compile("[" + re.escape(WHITESPACE) + "]+")


def trim(text: str) -> str:
    return text.strip(WHITESPACE)


def lower(text: str) -> str:
    return text.lower()


def upper(text: str) -> str:
    return text.upper()


def string(value: Any) -> str:
    """`String(value)` for the JSON values a vector can hold."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def utf16_key(text: str) -> bytes:
    """Sort key that orders like JavaScript's default sort(): by UTF-16 code unit, not by code point."""
    return text.encode("utf-16-be", "surrogatepass")


# --- localeCompare ---------------------------------------------------------------------------------------------

# primary order of ASCII punctuation in the root collation: whitespace, then these, then digits, then letters
_PUNCT = "_-,;:!?.'\"()[]{}@*/\\&#%`^+<=>|~$"
_SPACES = "".join(chr(cp) for cp in (9, 10, 11, 12, 13, 0x85, 0x2028, 0x2029, 0x20))
_PRIMARY: dict[str, int] = {}
for _i, _c in enumerate(_SPACES + _PUNCT):
    _PRIMARY[_c] = 10 + _i
for _i, _c in enumerate("0123456789"):
    _PRIMARY[_c] = 200 + _i
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    _PRIMARY[_c] = 300 + _i * 2
# expansions: the letters they sort as, with a tertiary difference
_EXPAND = {"ß": "ss", "æ": "ae", "œ": "oe", "Æ": "AE", "Œ": "OE"}
# secondary weight of the common combining marks (acute before grave, ...)
_ACCENT = {0x0301: 1, 0x0300: 2, 0x0306: 3, 0x0302: 4, 0x030C: 5, 0x030A: 6, 0x0303: 7, 0x0308: 8, 0x0327: 9}


def _elements(text: str) -> tuple[list[int], list[int], list[int]]:
    primary: list[int] = []
    secondary: list[int] = []
    tertiary: list[int] = []
    for ch in unicodedata.normalize("NFD", text):
        cp = ord(ch)
        if unicodedata.combining(ch):
            secondary.append(_ACCENT.get(cp, 100 + cp))
            continue
        for part, extra in ((_EXPAND[ch], 2),) if ch in _EXPAND else ((ch, 0),):
            for c in part:
                low = c.lower()
                if low in _PRIMARY:
                    primary.append(_PRIMARY[low])
                elif ord(c) == 0xA0:
                    primary.append(_PRIMARY[" "])
                    extra = 1
                elif cp < 0x80:
                    # a control character: not a letter, sorts before whitespace
                    primary.append(cp)
                else:
                    primary.append(1000 + ord(low[0]))
                secondary.append(0)
                tertiary.append((1 if c != low else 0) + extra * 2)
    return primary, secondary, tertiary


@lru_cache(maxsize=65536)
def locale_key(text: str) -> tuple[list[int], list[int], list[int]]:
    """Sort key for `localeCompare`: letters first, then accents, then case; compares like the three levels do."""
    return _elements(text)


def locale_compare(a: str, b: str) -> int:
    """`a.localeCompare(b)`: -1, 0 or 1. Differences of letter, then of accent, then of case (lower before upper)."""
    ka, kb = locale_key(a), locale_key(b)
    return 0 if ka == kb else (-1 if ka < kb else 1)
