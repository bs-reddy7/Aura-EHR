"""Independently stored, chained, HMAC-authenticated audit checkpoints.

File: ``<AURA_CHECKPOINT_DIR>/audit_checkpoints.jsonl``
  line 1  header  {type, format, install_id, fingerprints, created_at, mac}
  line n  entry   {n, seq, audit_mac, ts, prev_ckp_mac, ckp_mac}

``ckp_mac = HMAC(checkpoint_key, AURA-CKP-v1, {n, seq, audit_mac, ts, prev_ckp_mac, install_id})``;
the first entry chains to the header MAC. Entries are appended with flush + fsync.

Crash model: the database commits before its checkpoint is appended, so after a crash the
database may be *ahead* of the file, never behind. A final line without a terminating
newline is a *torn* write; anything else that fails to parse or verify is tampering.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

from . import clock
from .integrity import DOMAIN_CHECKPOINT, DOMAIN_CHECKPOINT_HEADER, mac, verify_mac

FILE_NAME = "audit_checkpoints.jsonl"
FORMAT = 1


class CheckpointError(RuntimeError):
    """The checkpoint file is missing, malformed, unauthenticated or inconsistent."""


@dataclass(frozen=True)
class Checkpoint:
    n: int
    seq: int
    audit_mac: str
    ts: str
    prev_ckp_mac: str
    ckp_mac: str


@dataclass
class CheckpointLog:
    header: dict
    entries: list[Checkpoint]
    torn_tail: str | None

    @property
    def last(self) -> Checkpoint | None:
        return self.entries[-1] if self.entries else None

    @property
    def head_mac(self) -> str:
        return self.entries[-1].ckp_mac if self.entries else self.header["mac"]


class CheckpointStore:
    def __init__(self, directory: Path | str, key: bytes, install_id: str | None):
        self.directory = Path(directory)
        self.path = self.directory / FILE_NAME
        self.key = key
        self.install_id = install_id

    # ---------- creation ----------
    def create(self, install_id: str, fingerprints: dict[str, str]) -> dict:
        self.directory.mkdir(parents=True, exist_ok=True)
        header_fields = {
            "type": "header",
            "format": FORMAT,
            "install_id": install_id,
            "fingerprints": fingerprints,
            "created_at": clock.now_iso(),
        }
        header = {**header_fields, "mac": mac(self.key, DOMAIN_CHECKPOINT_HEADER, header_fields)}
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        fd = os.open(self.path, flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(_line(header))
            fh.flush()
            os.fsync(fh.fileno())
        self.install_id = install_id
        return header

    def exists(self) -> bool:
        return self.path.is_file()

    def signature(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except FileNotFoundError:
            return None
        return (st.st_size, st.st_mtime_ns)

    # ---------- reading / verification ----------
    def read(self) -> CheckpointLog:
        if not self.path.is_file():
            raise CheckpointError(f"checkpoint file missing: {self.path}")
        raw = self.path.read_bytes()
        torn_tail = None
        if raw and not raw.endswith(b"\n"):
            cut = raw.rfind(b"\n") + 1
            torn_tail = raw[cut:].decode("utf-8", errors="replace")
            raw = raw[:cut]
        lines = raw.decode("utf-8").splitlines()
        if not lines:
            raise CheckpointError("checkpoint file has no header")
        try:
            header = json.loads(lines[0])
        except json.JSONDecodeError as exc:
            raise CheckpointError("checkpoint header is not valid JSON") from exc
        fields = {k: v for k, v in header.items() if k != "mac"}
        if header.get("type") != "header" or header.get("format") != FORMAT:
            raise CheckpointError("checkpoint header has an unknown format")
        if not verify_mac(self.key, DOMAIN_CHECKPOINT_HEADER, fields, header.get("mac")):
            raise CheckpointError("checkpoint header MAC is invalid (tampered file or wrong checkpoint key)")
        if self.install_id and header.get("install_id") != self.install_id:
            raise CheckpointError("checkpoint file belongs to a different installation")
        install_id = header["install_id"]

        entries: list[Checkpoint] = []
        prev = header["mac"]
        for number, text in enumerate(lines[1:], start=1):
            try:
                data = json.loads(text)
                entry = Checkpoint(**data)
            except (json.JSONDecodeError, TypeError) as exc:
                raise CheckpointError(f"checkpoint line {number} is malformed") from exc
            if entry.n != number:
                raise CheckpointError(f"checkpoint line {number} is out of sequence")
            if entry.prev_ckp_mac != prev:
                raise CheckpointError(f"checkpoint line {number} does not chain to its predecessor")
            if entries and entry.seq <= entries[-1].seq:
                raise CheckpointError(f"checkpoint line {number} does not advance the audit sequence")
            payload = _entry_payload(entry, install_id)
            if not verify_mac(self.key, DOMAIN_CHECKPOINT, payload, entry.ckp_mac):
                raise CheckpointError(f"checkpoint line {number} MAC is invalid")
            entries.append(entry)
            prev = entry.ckp_mac
        return CheckpointLog(header=header, entries=entries, torn_tail=torn_tail)

    # ---------- appending ----------
    def append(self, log_head_mac: str, n: int, seq: int, audit_mac: str) -> Checkpoint:
        fields = {
            "n": n,
            "seq": seq,
            "audit_mac": audit_mac,
            "ts": clock.now_iso(),
            "prev_ckp_mac": log_head_mac,
        }
        ckp_mac = mac(self.key, DOMAIN_CHECKPOINT, {**fields, "install_id": self.install_id})
        entry = Checkpoint(**fields, ckp_mac=ckp_mac)
        with open(self.path, "ab") as fh:
            fh.write(_line(asdict(entry)))
            fh.flush()
            os.fsync(fh.fileno())
        return entry

    def remove_torn_tail(self, recovery_dir: Path, torn: str) -> Path:
        """Preserve the torn fragment, then atomically rewrite the file without it."""
        recovery_dir.mkdir(parents=True, exist_ok=True)
        saved = recovery_dir / f"torn-{clock.utcnow().strftime('%Y%m%dT%H%M%S%f')}.txt"
        saved.write_text(torn, encoding="utf-8")
        raw = self.path.read_bytes()
        keep = raw[: raw.rfind(b"\n") + 1]
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "wb") as fh:
            fh.write(keep)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.path)
        return saved


def _entry_payload(entry: Checkpoint, install_id: str) -> dict:
    return {
        "n": entry.n,
        "seq": entry.seq,
        "audit_mac": entry.audit_mac,
        "ts": entry.ts,
        "prev_ckp_mac": entry.prev_ckp_mac,
        "install_id": install_id,
    }


def _line(obj: dict) -> bytes:
    return (json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
