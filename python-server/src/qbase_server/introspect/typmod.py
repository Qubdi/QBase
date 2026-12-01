"""Port of node-reference:server/src/introspect/typmod.ts: PostgreSQL keeps type parameters (length, precision, scale) in one integer,
atttypmod. This decodes it for the types where it means something."""

from __future__ import annotations

from typing import Any

_VARLEN = {"character varying", "character", "bit", "bit varying", "varchar", "bpchar", "char", "varbit"}
_TIME_LIKE = {
    "timestamp without time zone", "timestamp with time zone", "time without time zone", "time with time zone",
    "interval", "timestamp", "timestamptz", "time", "timetz",
}  # fmt: skip
_VARHDRSZ = 4


class DecodedTypmod(dict[str, Any]):
    """{"character_maximum_length", "precision"}, readable as keys and as attributes."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def decode_typmod(type_name: str, typmod: int) -> DecodedTypmod:
    none = DecodedTypmod({"character_maximum_length": None, "precision": None})
    if typmod < 0:
        return none
    base = type_name[:-2] if type_name.endswith("[]") else type_name
    base = base.lower()

    if base in _VARLEN:
        # bit types store the length directly; character types add a 4 byte header
        is_bit = base.startswith("bit") or base == "varbit"
        length = typmod if is_bit else typmod - _VARHDRSZ
        return DecodedTypmod({"character_maximum_length": str(length) if length > 0 else None, "precision": None})
    if base in ("numeric", "decimal"):
        m = typmod - _VARHDRSZ
        if m < 0:
            return none
        # PostgreSQL 15 allows a negative scale: the scale is an 11 bit signed number in the low bits, so its sign must
        # be extended
        raw_scale = m & 0x7FF
        scale = raw_scale - 0x800 if raw_scale & 0x400 else raw_scale
        return DecodedTypmod(
            {"character_maximum_length": None, "precision": {"precision": (m >> 16) & 0xFFFF, "scale": scale}}
        )
    if base in _TIME_LIKE:
        # interval typmod packs a field mask in the high bits; precision is the low 16
        p = typmod & 0xFFFF if base == "interval" else typmod
        return DecodedTypmod(
            {
                "character_maximum_length": None,
                "precision": None if p == 0xFFFF else {"precision": p, "scale": None},
            }
        )
    return none


def split_array_type(type_name: str) -> dict[str, Any]:
    """ "integer[]" -> {"base": "integer", "is_array": True}"""
    if not type_name.endswith("[]"):
        return {"base": type_name, "is_array": False}
    end = len(type_name)
    while end >= 2 and type_name.startswith("[]", end - 2):
        end -= 2
    return {"base": type_name[:end], "is_array": True}
