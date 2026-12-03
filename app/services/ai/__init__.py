"""AURA Intelligence: a constrained, patient-scoped assistant (docs/AI.md).

Every AI operation goes through ``gateway.py``. Providers receive only a minimized JSON
context built by the backend from verified, owned records; they have no tools, no
database, filesystem, network or credential access, and cannot write records.
"""
