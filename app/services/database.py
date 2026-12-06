"""SQLite engine configuration.

* ``PRAGMA foreign_keys=ON`` on every connection.
* WAL journal, ``synchronous=FULL`` (durability matters more than throughput here),
  ``busy_timeout`` and ``trusted_schema=OFF``.
* The pysqlite driver's implicit transaction handling is disabled and SQLAlchemy emits an
  explicit ``BEGIN`` so reads inside a transaction see one consistent snapshot.
* All writes are serialized by the writer lock (app/services/writer.py), so deferred
  transactions never race to upgrade to a write lock.
"""

from __future__ import annotations

from sqlalchemy import event
from sqlalchemy.engine import Engine

PRAGMAS = (
    "PRAGMA foreign_keys=ON",
    "PRAGMA journal_mode=WAL",
    "PRAGMA synchronous=FULL",
    "PRAGMA busy_timeout=10000",
    "PRAGMA trusted_schema=OFF",
)


def configure_engine(engine: Engine) -> None:
    if engine.dialect.name != "sqlite":  # pragma: no cover - SQLite is the approved store
        raise RuntimeError("AURA supports SQLite only")

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):
        dbapi_connection.isolation_level = None  # let SQLAlchemy control BEGIN
        cursor = dbapi_connection.cursor()
        for pragma in PRAGMAS:
            cursor.execute(pragma)
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(connection):
        connection.exec_driver_sql("BEGIN")


def database_uri(path: str) -> str:
    return "sqlite:///" + str(path).replace("\\", "/")
