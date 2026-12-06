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
from urllib.parse import urlsplit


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

    from app.config import BaseConfig
    from app.services.writer import ProcessLock

    checkpoint_dir = Path(os.environ.get("AURA_CHECKPOINT_DIR") or BaseConfig.runtime_settings()["AURA_CHECKPOINT_DIR"])
    server_lock = ProcessLock(checkpoint_dir / ".server.lock")
    if not server_lock.acquire():
        print("ERROR: another AURA server is already running for this installation.", file=sys.stderr)
        return 2

    try:
        app = create_app()
    except (KeyConfigurationError, ConfigurationError) as exc:
        print(f"ERROR: AURA refused to start: {exc}", file=sys.stderr)
        return 2
    lockdown = app.extensions["aura_integrity"].lockdown_reason
    if lockdown:
        print(f"WARNING: integrity lockdown — changes are refused: {lockdown}", file=sys.stderr)

    base = urlsplit(app.config["AURA_BASE_URL"])
    if _is_loopback(base.hostname or "") and (base.port or 80) != port:
        print(f"WARNING: AURA_BASE_URL is {app.config['AURA_BASE_URL']} but this server listens on port {port}; "
              "confirmation and reset links will point to the wrong port.", file=sys.stderr)
    print(f"AURA ({app.config['ENV_NAME']}) on http://{host}:{port}  — Ctrl+C to stop")
    serve(app, host=host, port=port, threads=8, ident="AURA")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
