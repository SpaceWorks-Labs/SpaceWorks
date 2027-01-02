"""The provider check of an adapter upload asks with the verified storage state (no database)."""
from types import SimpleNamespace

import pytest

from apps.devices import services_adapter_artifact_admission as admission
from apps.operations.cloud_quotas import storage as capacity
from apps.machines import service_storage
from apps.storage_capabilities import runtime
from apps.storage_capabilities.contracts import CapabilityError


class Contract:
    versioning = "never_versioned"

    def __init__(self):
        self.checked = []

    def presign_method(self, requested):
        return "post" if requested == "auto" else requested

    def validate_upload_limit(self, size):
        self.checked.append(size)


@pytest.fixture
def storage(monkeypatch, settings):
    settings.STORAGE_PRESIGN_METHOD, settings.EVIDENCE_URL_TTL_SECONDS = "auto", 300
    client = SimpleNamespace(meta=SimpleNamespace(endpoint_url="https://storage.example.test"))
    monkeypatch.setattr(service_storage, "_client", lambda: client)
    monkeypatch.setattr(service_storage, "_public_client", lambda: client)
    monkeypatch.setattr(capacity, "enabled", lambda: False)

    def connect(contract, *proven):
        state = SimpleNamespace(facts={"presign_methods": proven}) if contract else None
        monkeypatch.setattr(runtime, "capabilities_and_state", lambda *args, **kwargs: (contract, state))
        monkeypatch.setattr(runtime, "capabilities_for", lambda *args, **kwargs: contract)
    return connect


def test_a_server_without_a_storage_contract_accepts_an_upload(storage, settings):
    settings.STORAGE_PRESIGN_METHOD = "put"
    storage(None)
    admission._check_provider(4, 100)


def test_a_verified_upload_method_is_accepted_and_the_size_is_checked(storage):
    contract = Contract()
    storage(contract, "post")
    admission._check_provider(4, 100)
    assert contract.checked == [4]


def test_an_unverified_upload_method_is_refused(storage):
    storage(Contract(), "put")
    with pytest.raises(CapabilityError, match="storage_presign_method_unproven"):
        admission._check_provider(4, 100)
