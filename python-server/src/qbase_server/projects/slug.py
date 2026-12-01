"""Port of node-reference:server/src/projects/slug.ts: a project's URL piece, e.g. "My Team" -> "My-Team" in /My-Team/diagrams. Letters and
digits in any language are kept (they are URL-encoded in links)."""

from __future__ import annotations

import re
import unicodedata

from qbase_shared.js import WHITESPACE_RUN, trim

# paths the app already uses; a project may not take one of them
RESERVED_SLUGS = [
    "admin", "api", "assets", "auth", "diagrams", "examples", "health", "login", "logout", "projects", "s", "templates",
]  # fmt: skip


def slugify(name: str) -> str:
    text = WHITESPACE_RUN.sub("-", trim(unicodedata.normalize("NFC", name)))
    # \p{L} and \p{N}: the general categories Letter and Number
    text = "".join(c for c in text if unicodedata.category(c)[0] in ("L", "N") or c in "._-")
    text = re.sub(r"-{2,}", "-", text)
    return re.sub(r"^[-._]+|[-._]+\Z", "", text)


def slug_for(name: str) -> dict[str, object]:
    """The slug for a project name, or why the name cannot be used."""
    slug = slugify(name)
    if not slug:
        return {"ok": False, "error": "invalid_name"}
    if slug.lower() in RESERVED_SLUGS:
        return {"ok": False, "error": "reserved_name"}
    return {"ok": True, "slug": slug}
