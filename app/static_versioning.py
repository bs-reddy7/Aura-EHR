"""Cache-busting for static assets.

Static files are served with a cache lifetime (``SEND_FILE_MAX_AGE_DEFAULT``) while HTML is
``no-store``. Without versioned URLs a browser could combine a freshly rendered page with a
stylesheet or script it cached before an update. ``url_for("static", ...)`` therefore appends
``?v=<first 10 hex digits of the file's SHA-256>``; the digest is cached per file and
recomputed when the file's size or modification time changes. Only files inside the static
folder are considered (the filename comes from templates, never from requests). Web fonts
are left unversioned: stylesheets reference them by their plain URL (``@font-face``), so a
versioned preload link would not match and the font would be fetched twice.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from flask import Flask

UNVERSIONED_SUFFIXES = (".woff2", ".woff")


def register_static_versioning(app: Flask) -> None:
    if not app.static_folder:
        return
    static_root = Path(app.static_folder).resolve()
    digests: dict[str, tuple[int, int, str]] = {}

    def version_for(filename: str) -> str | None:
        path = (static_root / filename).resolve()
        if not path.is_relative_to(static_root) or not path.is_file():
            return None
        stat = path.stat()
        cached = digests.get(filename)
        if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
            return cached[2]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
        digests[filename] = (stat.st_mtime_ns, stat.st_size, digest)
        return digest

    @app.url_defaults
    def _add_static_version(endpoint: str, values: dict[str, Any]) -> None:
        if endpoint != "static" or "v" in values:
            return
        filename = values.get("filename")
        if isinstance(filename, str) and not filename.endswith(UNVERSIONED_SUFFIXES):
            version = version_for(filename)
            if version:
                values["v"] = version
