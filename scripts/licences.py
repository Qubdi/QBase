#!/usr/bin/env python3
"""Licence check of what the server image ships: every package in uv.lock that the project's runtime dependencies reach
(the dev and test groups are left out), with the licence its installed metadata declares, against a policy.

Policy: a package passes when every licence it declares is on ALLOWED (a permissive licence, or the weak copyleft ones
below that are fine to use unmodified as a library). Anything else, or a package with no licence metadata, fails unless
it is listed in REVIEWED with the reason it was accepted. Stdlib only. Run it where the locked packages are installed:

    uv sync --frozen --no-dev && uv run --no-sync python scripts/licences.py

`bash scripts/licences.sh` does that in the tests' Docker image (CI runs it). Prints a CSV (package, version, licence,
verdict); exit status 1 when anything needs review."""

from __future__ import annotations

import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

ALLOWED = {
    "MIT", "MIT-0", "ISC", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "0BSD", "Unlicense", "CC0-1.0",
    "PSF-2.0", "Python-2.0", "Zlib",
    # weak copyleft, used as a library without changes
    "MPL-2.0", "LGPL-3.0-only", "LGPL-3.0-or-later", "LGPL-2.1-only", "LGPL-2.1-or-later",
}  # fmt: skip

# trove classifier to SPDX id, for packages that declare only a classifier
CLASSIFIERS = {
    "License :: OSI Approved :: MIT License": "MIT",
    "License :: OSI Approved :: BSD License": "BSD-3-Clause",
    "License :: OSI Approved :: Apache Software License": "Apache-2.0",
    "License :: OSI Approved :: ISC License (ISCL)": "ISC",
    "License :: OSI Approved :: Python Software Foundation License": "PSF-2.0",
    "License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "License :: OSI Approved :: GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "License :: OSI Approved :: GNU Lesser General Public License v3 or later (LGPLv3+)": "LGPL-3.0-or-later",
    "License :: OSI Approved :: The Unlicense (Unlicense)": "Unlicense",
    "License :: CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
    "License :: Public Domain": "Unlicense",
}

# free-text `License:` values that are really one of the ids above
TEXT_ALIASES = {
    "MIT LICENSE": "MIT",
    "MIT": "MIT",
    "BSD": "BSD-3-Clause",
    "BSD LICENSE": "BSD-3-Clause",
    "BSD-3-CLAUSE": "BSD-3-Clause",
    "APACHE 2.0": "Apache-2.0",
    "APACHE-2.0": "Apache-2.0",
    "APACHE SOFTWARE LICENSE": "Apache-2.0",
    "APACHE LICENSE, VERSION 2.0": "Apache-2.0",
}

# packages accepted although the policy does not pass them: name -> why. Empty is the aim.
REVIEWED: dict[str, str] = {
    # a Windows-only dependency (a marker in uv.lock): never installed in the Linux image, so no metadata to read
    "tzdata": "Apache-2.0 per its project page; Windows only",
}

ROOT = Path(__file__).resolve().parent.parent


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def runtime_packages(lock: dict) -> list[str]:
    """The names reachable from the project's own runtime dependencies (not its dependency groups)."""
    by_name = {norm(p["name"]): p for p in lock["package"]}
    root = next(p for p in lock["package"] if p.get("source", {}).get("virtual") == ".")
    todo = [norm(d["name"]) for d in root.get("dependencies", [])]
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        if name in seen or name not in by_name:
            continue
        seen.add(name)
        todo += [norm(d["name"]) for d in by_name[name].get("dependencies", [])]
    return sorted(seen)


def declared(meta: metadata.PackageMetadata) -> list[str]:
    """The licences a package declares, as SPDX-like ids (or the raw text when it is not one we know)."""
    expr = meta.get("License-Expression")
    if expr:
        return [i for i in re.findall(r"[A-Za-z0-9.+-]+", expr) if i.upper() not in ("AND", "OR", "WITH")]
    found = [CLASSIFIERS[c] for c in meta.get_all("Classifier") or [] if c in CLASSIFIERS]
    if found:
        return found
    text = (meta.get("License") or "").strip()
    if text and "\n" not in text and len(text) < 80:
        return [TEXT_ALIASES.get(text.upper(), text)]
    return []


def main() -> int:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    versions = {norm(p["name"]): p["version"] for p in lock["package"]}
    failed = 0
    print("package,version,licence,verdict")
    for name in runtime_packages(lock):
        try:
            licences = declared(metadata.metadata(name))
        except metadata.PackageNotFoundError:
            licences = []
            shown = "NOT INSTALLED"
        else:
            shown = " AND ".join(licences) if licences else "UNKNOWN"
        ok = bool(licences) and all(i in ALLOWED for i in licences)
        if ok:
            verdict = "ok"
        elif name in REVIEWED:
            verdict = f"reviewed: {REVIEWED[name]}"
        else:
            verdict, failed = "NEEDS REVIEW", failed + 1
        print(f"{name},{versions[name]},{shown.replace(',', ' ')},{verdict.replace(',', ' ')}")
    if failed:
        print(f"{failed} package(s) need review: add their licence to ALLOWED or the package to REVIEWED", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
