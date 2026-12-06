"""Operator CLI (privileged operations are CLI-only).

    python -m app.cli init-keys            create the four keys (new installation only)
    python -m app.cli init-db              create the database + checkpoint file (new installation only)
    python -m app.cli verify [--expect D]  read-only integrity verification; exit 1 on fatal findings
    python -m app.cli checkpoint-digest    print the latest checkpoint digest to retain OUTSIDE this machine
    python -m app.cli seed-demo --username U   add the fictional demo patients to a confirmed doctor's account
    python -m app.cli image-orphans [--quarantine]   list (or move aside) unreferenced image files
    python -m app.cli open-link [--purpose P] [--no-browser]   development only: open the newest
                                           confirmation/reset link from this installation's demo inbox
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import BaseConfig, ConfigurationError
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
    print("Next: python -m app.cli init-db")
    return 0


def _app(mode: str, env: str | None, overrides: dict | None = None):
    from . import create_app

    return create_app(env, overrides, mode=mode)


def cmd_init_db(args: argparse.Namespace) -> int:
    try:
        app = _app("init", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    rt = app.extensions["aura_integrity"]
    print(f"Initialized installation {rt.install_id}")
    print(f"  database    {app.config['AURA_DB_PATH']}")
    print(f"  checkpoints {rt.store.path}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    try:
        app = _app("verify", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    rt = app.extensions["aura_integrity"]
    result = app.extensions["aura_verification"]
    print(f"Installation {rt.install_id}")
    print(f"  audit head      seq {result.head[0]}")
    print(f"  checkpoints     {result.ckp_n} entries")
    print(f"  tracked objects {len(result.expected)}")
    exit_code = 0
    if args.expect:
        entries = rt.store.read().entries
        if any(e.ckp_mac.startswith(args.expect.lower()) for e in entries) and len(args.expect) >= 16:
            print(f"  expected digest {args.expect[:16]}... FOUND in the checkpoint chain")
        else:
            print(f"  expected digest {args.expect[:16]}... NOT FOUND - possible rollback of database and checkpoints")
            exit_code = 1
    if not result.findings:
        print("RESULT: OK - no findings")
        return exit_code
    for f in result.findings:
        print(f"  [{f.severity.upper():6}] {f.code}: {f.target} {f.detail}".rstrip())
    if result.fatal:
        print("RESULT: FAILED - the application runs in integrity lockdown until resolved")
        return 1
    print("RESULT: OK with object-level findings (affected objects are refused at use)")
    return exit_code or (1 if any(f.severity == "object" for f in result.findings) else 0)


def cmd_checkpoint_digest(args: argparse.Namespace) -> int:
    try:
        app = _app("verify", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    rt = app.extensions["aura_integrity"]
    last = rt.store.read().last
    if last is None:
        print("No checkpoints yet.")
        return 1
    print(f"checkpoint n={last.n} seq={last.seq} ts={last.ts}")
    print(f"digest {last.ckp_mac}")
    print("Record this digest outside this machine. Later: python -m app.cli verify --expect <digest>")
    return 0


def cmd_seed_demo(args: argparse.Namespace) -> int:
    try:
        app = _app("serve", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    from .services.demo_seed import SeedError, seed_demo
    from .services.transactions import IntegrityLockdown

    rt = app.extensions["aura_integrity"]
    if rt.lockdown_reason:
        print(f"ERROR: integrity lockdown ({rt.lockdown_reason}); run verify first.", file=sys.stderr)
        return 1
    with app.app_context():
        try:
            counts = seed_demo(args.username)
        except SeedError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except IntegrityLockdown as exc:
            print(f"ERROR: writes refused ({exc}). Run python -m app.cli verify.", file=sys.stderr)
            return 1
    print(f"Seeded {counts['patients']} fictional patients, {counts['entries']} clinical entries "
          f"and {counts['updates']} demonstration revisions (provenance curated-demo-v1).")
    print("All writes were signed, audited and checkpointed.")
    return 0


def cmd_image_orphans(args: argparse.Namespace) -> int:
    try:
        app = _app("verify", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    from .services import images

    rt = app.extensions["aura_integrity"]
    with app.app_context(), rt.writer.hold():
        orphans = images.find_orphans()
        if not orphans:
            print("No orphaned image files.")
            return 0
        print(f"{len(orphans)} unreferenced file(s) (not served by any route):")
        for path in orphans:
            print(f"  {path.parent.name}/{path.name}  {path.stat().st_size} bytes")
        if args.quarantine:
            moved = images.quarantine(orphans)
            print(f"Moved {len(moved)} file(s) to {images.upload_root() / 'orphaned'} (nothing was deleted).")
        else:
            print("Re-run with --quarantine to move them aside. Files are never deleted by AURA.")
    return 0


def cmd_open_link(args: argparse.Namespace) -> int:
    """Development only. Opens the newest link from THIS installation's demo inbox folder. It does
    not confirm or reset anything: the page it opens still needs its button (CSRF-protected POST)."""
    try:
        app = _app("verify", args.env, args.overrides)
    except (ConfigurationError, KeyConfigurationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    from .services import demo_inbox

    if not demo_inbox.enabled(app.config):
        print("ERROR: the demo inbox is available only with AURA_ENV=development and the outbox mail backend. "
              "This terminal does not have the server's settings; run  .\\start-demo.ps1 -OpenLink  instead.",
              file=sys.stderr)
        return 2
    with app.app_context():
        folder = demo_inbox.folder(app.config)
    found = demo_inbox.latest(folder, app.config["AURA_BASE_URL"], args.purpose)
    if found is None:
        print(f"No {args.purpose or 'confirmation or reset'} link for this installation in {folder}")
        return 1
    path, fields = found
    print(f"{fields.get('purpose', '?')} for {fields.get('recipient', '?')}")
    print(f"  created {fields.get('created', '?')}, expires {fields.get('expires', '?')}")
    print(f"  file    {path}")
    if args.no_browser:
        print("Open the file and Ctrl+click the link.")
        return 0
    import webbrowser

    if webbrowser.open(fields["link"]):
        print("Opened in the default browser. Nothing changes until you press the button on that page.")
        return 0
    print("Could not start a browser. Open the file above and Ctrl+click the link.")
    return 1


def main(argv: list[str] | None = None, *, env: str | None = None, overrides: dict | None = None) -> int:
    _load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="AURA operator CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-keys", help="Create the four keys for a NEW installation (refuses to overwrite)")
    sub.add_parser("init-db", help="Create the database and checkpoint file for a NEW installation")
    verify = sub.add_parser("verify", help="Read-only integrity verification")
    verify.add_argument("--expect", help="a checkpoint digest retained outside this machine")
    sub.add_parser("checkpoint-digest", help="Print the latest checkpoint digest")
    seed = sub.add_parser("seed-demo", help="Add fictional demonstration patients to a confirmed doctor's account")
    seed.add_argument("--username", required=True, help="username of an existing, confirmed doctor")
    orphans = sub.add_parser("image-orphans", help="List unreferenced image files (operator review)")
    orphans.add_argument("--quarantine", action="store_true", help="move them to <AURA_UPLOAD_DIR>/orphaned")
    link = sub.add_parser("open-link", help="Development only: open the newest link from this installation's demo inbox")
    link.add_argument("--purpose", choices=("confirmation", "reset"), help="only this kind of link")
    link.add_argument("--no-browser", action="store_true", help="print where the file is instead of opening it")
    args = parser.parse_args(argv)
    args.env, args.overrides = env, overrides
    handlers = {
        "init-keys": cmd_init_keys,
        "init-db": cmd_init_db,
        "verify": cmd_verify,
        "checkpoint-digest": cmd_checkpoint_digest,
        "seed-demo": cmd_seed_demo,
        "image-orphans": cmd_image_orphans,
        "open-link": cmd_open_link,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
