"""Run AURA locally with Waitress (Windows-friendly, production-grade WSGI server).

    .\\.venv\\Scripts\\python.exe run.py

Binds to 127.0.0.1 by default. Non-loopback binding requires AURA_ALLOW_NON_LOOPBACK=1
and is unsupported until a TLS mode exists (see docs/ARCHITECTURE.md).
"""

from __future__ import annotations

import ipaddress
import os
import sys
from pathlib import Path


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main() -> int:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

    from waitress import serve

    from app import create_app
    from app.config import ConfigurationError
    from app.security.keys import KeyConfigurationError

    host = os.environ.get("AURA_HOST", "127.0.0.1")
    port = int(os.environ.get("AURA_PORT", "5000"))
    if not _is_loopback(host) and os.environ.get("AURA_ALLOW_NON_LOOPBACK") != "1":
        print(f"ERROR: refusing to bind to non-loopback address {host!r}.", file=sys.stderr)
        return 2

    try:
        app = create_app()
    except (KeyConfigurationError, ConfigurationError) as exc:
        print(f"ERROR: AURA refused to start: {exc}", file=sys.stderr)
        return 2

    print(f"AURA ({app.config['ENV_NAME']}) on http://{host}:{port}  — Ctrl+C to stop")
    serve(app, host=host, port=port, threads=8, ident="AURA")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
