"""EVT-ROLES safety net (decision 1169): re-applies the roles/tenancy promotion over every events matrix after they all load.

This module owns NO keys. Other lanes rewrite ``matrix_events_*.py`` wholesale while promoting their states cells, which
silently drops the ``apply`` call each file carries at its end; the registry loader imports ``matrix_*`` modules in name
order, so this one runs last and applies the same idempotent promotion to the already-loaded entries (it only fills
UNCOVERED cells and only removes the reviewed wrong citations).
"""
import importlib

from .evtr_evidence import apply

EDIT_FLOW_MATRIX: dict = {}

for _suffix in ("", "_2", "_3", "_4", "_5", "_6", "_7"):
    apply(importlib.import_module(f"tests.flows.matrix_events{_suffix}").EDIT_FLOW_MATRIX)
