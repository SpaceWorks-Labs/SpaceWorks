"""A stored file keeps its ending when a move gives it a new name; the upload rules of today do not apply to it."""
from types import SimpleNamespace

import pytest

from apps.machines.storage import assert_machine_object_key_for_makerspace
from apps.maintenance.storage import assert_log_document_object_key
from apps.procurement.storage import assert_receipt_object_key_for_makerspace
from apps.tenant_migration import unique_value_generators as generators
from apps.warranty.storage import assert_warranty_object_key_for_makerspace

TARGET = SimpleNamespace(pk=8)
KINDS = {"machine": (generators.machine_document_key, assert_machine_object_key_for_makerspace),
         "maintenance": (generators.maintenance_document_key,
                         lambda key, space: assert_log_document_object_key(key, space, 4)),
         "receipt": (generators.receipt_key, assert_receipt_object_key_for_makerspace),
         "warranty": (generators.warranty_document_key, assert_warranty_object_key_for_makerspace)}


@pytest.fixture(autouse=True)
def machine_of_the_log(monkeypatch):
    from apps.maintenance.models import MaintenanceLog

    monkeypatch.setattr(MaintenanceLog, "objects", SimpleNamespace(
        values_list=lambda *_args, **_kwargs: SimpleNamespace(get=lambda **_lookup: 4)))


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("ending", [".pdf", ".PDF", ".dwg", ".exe", ""])
def test_a_stored_file_keeps_its_ending_whatever_an_upload_may_have_today(settings, kind, ending):
    settings.MACHINE_DOC_ALLOWED_EXT, settings.MACHINE_DOC_ALLOWED_MIME = ["png"], ["image/png"]
    make, _check = KINDS[kind]
    made = make({"log_id": 5}, TARGET, f"old/v1.2/drawing{ending}")
    folder, name = made.rsplit("/", 1)
    assert "/8" in folder and name[32:] == ending
    assert made != make({"log_id": 5}, TARGET, f"old/v1.2/drawing{ending}")


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_the_new_name_lies_where_an_upload_of_today_puts_it(kind):
    make, check = KINDS[kind]
    check(make({"log_id": 5}, TARGET, "old/drawing.pdf"), 8)
