"""Full installation verification, reconciliation and the in-memory integrity runtime.

Startup sequence (also used by ``python -m app.cli verify`` without repairs):
  1. installation_meta present, MAC valid (fingerprints are checked by create_app).
  2. checkpoint file present, header + every entry authenticated and chained;
     a torn final line is preserved in recovery/ and removed (repair mode only).
  3. audit chain walked: contiguous seq, valid MACs, correct linkage.
  4. checkpoints vs chain: every checkpointed (seq, audit_mac) must exist in the chain;
     checkpoint ahead of the chain = truncation/rollback (fatal); chain ahead of the last
     checkpoint = crash between commit and checkpoint (recoverable: checkpoints appended).
  5. expected state built from authenticated audit events; every auth row reconciled
     (MAC + latest audited state); audited objects missing from the DB are reported.

Fatal findings put the application into integrity lockdown: all writes refused.
Object findings quarantine the object (its rows fail checks at use time).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from flask import Flask, current_app
from sqlalchemy import select

from ..models import AuthToken, InstallationMeta, User, UserSession, db
from ..security.keys import KeyRing
from . import audit, clock
from .auth_state import (
    SESSION,
    TOKEN,
    USER,
    session_mac_valid,
    state_of,
    token_mac_valid,
    user_mac_valid,
)
from .checkpoints import CheckpointError, CheckpointStore
from .integrity import DOMAIN_META, verify_mac
from .writer import WriterLock

FATAL, OBJECT, NOTICE = "fatal", "object", "notice"
CLINICAL_TYPES = ("patient", "clinical_entry", "patient_image", "ai_draft")


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    target: str
    detail: str = ""


@dataclass
class VerificationResult:
    findings: list[Finding]
    expected: dict
    record_links: dict
    head: tuple[int, str]
    ckp_n: int
    ckp_head_mac: str
    recovered: list[str]
    install_id: str | None

    @property
    def fatal(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == FATAL]


@dataclass
class IntegrityRuntime:
    keys: KeyRing
    store: CheckpointStore
    writer: WriterLock
    recovery_dir: Path
    install_id: str | None = None
    lockdown_reason: str | None = None
    findings: list[Finding] = field(default_factory=list)
    expected: dict = field(default_factory=dict)
    # (target_type, public_id) -> (patient public_id, owner public_id) for clinical records,
    # from authenticated audit state events (used to detect wholesale record deletion)
    record_links: dict = field(default_factory=dict)
    head: tuple[int, str] = (0, audit.GENESIS_MAC)
    ckp_n: int = 0
    ckp_head_mac: str = ""
    ckp_sig: tuple | None = None
    verified_at: str | None = None
    reported: set = field(default_factory=set)

    def apply(self, result: VerificationResult) -> None:
        self.findings = result.findings
        self.expected = result.expected
        self.record_links = result.record_links
        self.head = result.head
        self.ckp_n = result.ckp_n
        self.ckp_head_mac = result.ckp_head_mac
        self.ckp_sig = self.store.signature()
        self.verified_at = clock.now_iso()
        self.install_id = result.install_id or self.install_id
        fatal = result.fatal
        if fatal:
            self.lockdown_reason = "; ".join(f"{f.code}: {f.detail}" for f in fatal)


def get_runtime(app: Flask | None = None) -> IntegrityRuntime:
    return (app or current_app).extensions["aura_integrity"]


def meta_payload(meta: InstallationMeta) -> dict:
    return {
        "install_id": meta.install_id,
        "schema_version": meta.schema_version,
        "created_at": meta.created_at,
        "fingerprints": {
            "session": meta.fpr_session,
            "record": meta.fpr_record,
            "audit": meta.fpr_audit,
            "checkpoint": meta.fpr_checkpoint,
        },
    }


def verify_installation(rt: IntegrityRuntime, *, repair: bool) -> VerificationResult:
    keys = rt.keys
    findings: list[Finding] = []
    recovered: list[str] = []

    meta = db.session.get(InstallationMeta, 1)
    install_id = None
    if meta is None:
        findings.append(Finding(FATAL, "meta_missing", "installation_meta"))
    elif not verify_mac(keys.audit, DOMAIN_META, meta_payload(meta), meta.row_mac):
        findings.append(Finding(FATAL, "meta_mac_invalid", "installation_meta"))
    else:
        install_id = meta.install_id
        rt.store.install_id = install_id

    # --- checkpoint file ---
    log = None
    try:
        log = rt.store.read()
        if log.torn_tail is not None:
            if repair:
                saved = rt.store.remove_torn_tail(rt.recovery_dir, log.torn_tail)
                recovered.append(f"torn checkpoint tail preserved in {saved.name}")
                log = rt.store.read()
            else:
                findings.append(Finding(NOTICE, "checkpoint_torn_tail", "checkpoint", "recoverable at next start"))
    except CheckpointError as exc:
        findings.append(Finding(FATAL, "checkpoint_invalid", "checkpoint", str(exc)))

    # --- audit chain ---
    chain = audit.verify_chain(keys)
    if not chain.ok:
        findings.append(Finding(FATAL, "audit_chain_invalid", "audit_events", chain.error or ""))

    ckp_n = len(log.entries) if log else 0
    ckp_head_mac = log.head_mac if log else ""

    # --- checkpoints vs chain ---
    if log is not None and chain.ok:
        last_seq = log.last.seq if log.last else 0
        if last_seq > chain.head_seq:
            findings.append(
                Finding(
                    FATAL,
                    "audit_truncated_or_rolled_back",
                    "audit_events",
                    f"checkpoint records seq {last_seq}, database head is seq {chain.head_seq}",
                )
            )
        else:
            mismatch = next(
                (e for e in log.entries if chain.macs_by_seq.get(e.seq) != e.audit_mac), None
            )
            if mismatch is not None:
                findings.append(
                    Finding(FATAL, "checkpoint_mismatch", "audit_events", f"seq {mismatch.seq} differs from checkpoint")
                )
            elif last_seq < chain.head_seq:
                if repair:
                    for seq in range(last_seq + 1, chain.head_seq + 1):
                        entry = rt.store.append(ckp_head_mac, ckp_n + 1, seq, chain.macs_by_seq[seq])
                        ckp_n, ckp_head_mac = entry.n, entry.ckp_mac
                    recovered.append(f"checkpoints appended for seq {last_seq + 1}..{chain.head_seq}")
                else:
                    findings.append(
                        Finding(NOTICE, "checkpoint_behind", "checkpoint", f"seq {last_seq + 1}..{chain.head_seq} not yet checkpointed")
                    )

    # --- expected state and reconciliation ---
    expected: dict = {}
    record_links: dict = {}
    if chain.ok:
        for event in chain.state_events:
            expected[(event.target_type, event.target_public_id)] = (event.version_no, event.version_mac_digest)
            if event.target_type in CLINICAL_TYPES:
                record_links[(event.target_type, event.target_public_id)] = (
                    event.patient_public_id,
                    event.owner_public_id,
                )
        findings.extend(_reconcile(keys, expected))

    return VerificationResult(
        findings=findings,
        expected=expected,
        record_links=record_links,
        head=(chain.head_seq, chain.head_mac) if chain.ok else audit.head_tuple(),
        ckp_n=ckp_n,
        ckp_head_mac=ckp_head_mac,
        recovered=recovered,
        install_id=install_id,
    )


def _reconcile(keys: KeyRing, expected: dict) -> list[Finding]:
    from ..models import ClinicalEntry, Patient, PatientImage
    from .records import ENTRY, IMAGE, RecordIntegrityError, verify_entry, verify_image, verify_patient
    findings: list[Finding] = []
    seen: set = set()

    def check(target_type, row, mac_ok):
        key = (target_type, row.public_id)
        seen.add(key)
        if not mac_ok:
            findings.append(Finding(OBJECT, "mac_invalid", f"{target_type}:{row.public_id}"))
        elif key not in expected:
            findings.append(Finding(OBJECT, "not_in_audit_state", f"{target_type}:{row.public_id}"))
        elif expected[key] != state_of(row):
            findings.append(Finding(OBJECT, "stale_or_replayed_state", f"{target_type}:{row.public_id}"))

    users = {u.id: u for u in db.session.execute(select(User)).scalars()}
    for u in users.values():
        check(USER, u, user_mac_valid(keys, u))
    for s in db.session.execute(select(UserSession)).scalars():
        owner = users.get(s.user_id)
        check(SESSION, s, owner is not None and session_mac_valid(keys, s, owner.public_id))
    for t in db.session.execute(select(AuthToken)).scalars():
        owner = users.get(t.user_id)
        check(TOKEN, t, owner is not None and token_mac_valid(keys, t, owner.public_id))

    patients = {p.id: p for p in db.session.execute(select(Patient)).scalars()}
    for patient in patients.values():
        key = ('patient', patient.public_id)
        seen.add(key)
        owner = users.get(patient.owner_id)
        try:
            if owner is None:
                raise RecordIntegrityError('missing owner')
            verify_patient(patient, owner, expected, keys)
        except RecordIntegrityError:
            findings.append(Finding(OBJECT, 'clinical_integrity_failure', f'patient:{patient.public_id}'))

    for entry in db.session.execute(select(ClinicalEntry)).scalars():
        seen.add((ENTRY, entry.public_id))
        patient = patients.get(entry.patient_id)
        owner = users.get(patient.owner_id) if patient is not None else None
        try:
            if owner is None:
                raise RecordIntegrityError('missing patient or owner')
            verify_entry(entry, patient, owner, expected, keys)
        except RecordIntegrityError:
            findings.append(Finding(OBJECT, 'clinical_integrity_failure', f'{ENTRY}:{entry.public_id}'))

    for image in db.session.execute(select(PatientImage)).scalars():
        seen.add((IMAGE, image.public_id))
        patient = patients.get(image.patient_id)
        owner = users.get(patient.owner_id) if patient is not None else None
        try:
            if owner is None:
                raise RecordIntegrityError('missing patient or owner')
            verify_image(image, patient, owner, expected, keys, content=True)
        except RecordIntegrityError:
            findings.append(Finding(OBJECT, 'clinical_integrity_failure', f'{IMAGE}:{image.public_id}'))

    from ..models import AIDraft
    try:   # Intelligence is optional and will be removed from the assessment release
        from .ai.drafts import verify_draft
        drafts = db.session.execute(select(AIDraft)).scalars().all()
    except ImportError:  # pragma: no cover - only without the Intelligence package
        drafts = []
    for draft in drafts:
        seen.add(("ai_draft", draft.public_id))
        patient = patients.get(draft.patient_id)
        owner = users.get(patient.owner_id) if patient is not None else None
        try:
            if owner is None:
                raise RecordIntegrityError('missing patient or owner')
            verify_draft(draft, patient, owner, expected, keys)
        except RecordIntegrityError:
            findings.append(Finding(OBJECT, 'clinical_integrity_failure', f'ai_draft:{draft.public_id}'))

    for key in expected:
        if key[0] in (USER, SESSION, TOKEN) + CLINICAL_TYPES and key not in seen:
            findings.append(Finding(OBJECT, "missing_row", f"{key[0]}:{key[1]}", "audited object deleted from database"))
    return findings
