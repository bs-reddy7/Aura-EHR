"""Operator CLI (privileged operations are CLI-only).

Usage:  python -m app.cli init-keys

Milestone 1 provides only ``init-keys``. Further commands (verify, checkpoint-digest,
seed-demo, ...) are added in their milestones.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import BaseConfig
from .security.keys import KEY_NAMES, KeyConfigurationError, create_keys


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover
        return
    load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=False)


def cmd_init_keys(_args: argparse.Namespace) -> int:
    settings = BaseConfig.runtime_settings()
    key_dir = Path(settings["AURA_KEY_DIR"])
    try:
        fingerprints = create_keys(
            key_dir,
            db_path=Path(settings["AURA_DB_PATH"]),
            checkpoint_dir=Path(settings["AURA_CHECKPOINT_DIR"]),
        )
    except KeyConfigurationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(f"Created {len(KEY_NAMES)} keys in {key_dir}")
    for name, fpr in fingerprints.items():
        print(f"  {name:<10} fingerprint {fpr}")
    print("Back up this directory separately from the database. Never commit it.")
    print("Restrict access on Windows, e.g.:  icacls \"<dir>\" /inheritance:r /grant:r \"%USERNAME%:(OI)(CI)F\"")
    return 0


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="AURA operator CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-keys", help="Create the four keys for a NEW installation (refuses to overwrite)")
    args = parser.parse_args(argv)
    handlers = {"init-keys": cmd_init_keys}
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
