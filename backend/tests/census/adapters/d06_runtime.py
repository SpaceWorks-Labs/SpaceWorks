"""D06 restores real storage functions hidden by the suite's evidence fixture."""
import pytest

from apps.evidence import storage
from tests.census.fixtures_census_D02 import seed_context as module_seed

# Capture during collection, before function-scoped autouse monkeypatches run.
REAL_EVIDENCE = {name: getattr(storage, name) for name in (
    "object_exists", "validate_evidence_object")}


@pytest.fixture
def real_evidence_storage(evidence_objects_exist_by_default, monkeypatch):
    for name, function in REAL_EVIDENCE.items():
        monkeypatch.setattr(storage, name, function)


__all__ = ["module_seed", "real_evidence_storage"]
