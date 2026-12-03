"""Explicit installation initialization (``python -m app.cli init-db``).

Never recreates an existing installation: refuses if the database file exists or the
checkpoint directory is not empty. Order: checkpoint header → schema + triggers →
immutable installation_meta → genesis audit event → first checkpoint.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import Flask
from sqlalchemy import text

from ..config import ConfigurationError
from ..models import APPEND_ONLY_TRIGGERS, SCHEMA_VERSION, InstallationMeta, db
from ..security.keys import KeyRing, existing_install_markers
from . import audit, clock
from .integrity import DOMAIN_META, mac
from .verification import IntegrityRuntime, meta_payload


def initialize_installation(app: Flask, rt: IntegrityRuntime) -> str:
    db_path = Path(app.config["AURA_DB_PATH"])
    markers = existing_install_markers(db_path, Path(app.config["AURA_CHECKPOINT_DIR"]))
    if markers:
        raise ConfigurationError(
            "Refusing to initialize: an installation already exists (" + "; ".join(markers) + ")."
        )
    keys: KeyRing = rt.keys
    fingerprints = keys.fingerprints()
    install_id = str(uuid.uuid4())
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with rt.writer.hold():
        rt.store.create(install_id, fingerprints)
        db.create_all()
        with db.engine.begin() as conn:
            for ddl in APPEND_ONLY_TRIGGERS:
                conn.execute(text(ddl))
        meta = InstallationMeta(
            id=1,
            install_id=install_id,
            schema_version=SCHEMA_VERSION,
            created_at=clock.now_iso(),
            fpr_session=fingerprints["session"],
            fpr_record=fingerprints["record"],
            fpr_audit=fingerprints["audit"],
            fpr_checkpoint=fingerprints["checkpoint"],
            row_mac="",
        )
        meta.row_mac = mac(keys.audit, DOMAIN_META, meta_payload(meta))
        db.session.add(meta)
        event = audit.append(
            keys,
            action="INSTALL_INITIALIZED",
            outcome="info",
            details={"schema_version": SCHEMA_VERSION},
        )
        db.session.commit()
        rt.store.append(rt.store.read().head_mac, 1, event.seq, event.mac)
    return install_id
