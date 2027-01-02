"""A file and the row that names it always arrive under one key, also when that key is taken here.

Both spaces are in one database, so the old space plays the other space of the new server: its rows name the very
keys that the archive brings.
"""
import re

import pytest
from django.apps import apps

from apps.machines.storage import document_download_mime, document_download_name
from apps.tenant_migration import object_storage
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from apps.tenant_migration.unique_values import DEPLOYMENT_GLOBAL_UNIQUE_RULES
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.collecting_import import stand_in
from tests.tenant_migration.made_up_rows import make_rows
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture
from tests.tenant_migration.test_every_model_roundtrip import any_source_file  # noqa: F401 - fixture

PARENTS = ["machines.MachineType", "machines.Machine", "maintenance.MaintenanceLog", "inventory.InventoryProduct",
           "inventory.InventoryAsset", "procurement.ToBuyItem", "warranty.Warranty"]
FILES = ["machines.MachineDocument", "maintenance.MaintenanceLogDocument", "procurement.ToBuyReceipt",
         "warranty.WarrantyDocument"]


def test_every_kind_of_row_with_a_unique_file_key_reserves_it():
    named = {label for label, rule in DEPLOYMENT_GLOBAL_UNIQUE_RULES if rule == "field:object_key"}
    assert set(FILES) < named
    assert named < set(object_storage._private_key_owners())


@pytest.mark.parametrize("key,ending", [
    ("machines/1/manual.pdf", ".pdf"), ("machines/1/OLD.STEP", ".STEP"), ("machines/1/no-ending", ""),
    ("machines/v1.2/file", ""), ("machines/1/a.pdf?x=.%2e", ""), ("machines/1/a.averyveryverylongending", ""),
])
def test_a_new_name_keeps_the_ending_a_download_needs(monkeypatch, key, ending):
    monkeypatch.setattr(object_storage, "_occupied", lambda _kind, candidate: candidate == key)
    chosen, renamed = object_storage.choose_target_key("private", key, "7")
    assert renamed and re.fullmatch(r"migrated-objects/7/[0-9a-f]{32}" + re.escape(ending), chosen)
    if ending == ".pdf":
        assert document_download_mime(chosen) == "application/pdf"
        assert document_download_name(chosen, "manual.pdf") == "manual.pdf"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("has_file", [True, False], ids=["with-its-file", "its-file-is-gone"])
def test_a_key_another_space_names_gives_the_row_and_its_file_one_new_key(
        memory_objects, any_source_file, monkeypatch, has_file):  # noqa: F811
    others = {}

    def prepare(space, user, _request):
        made = {"makerspaces.Makerspace": space, "accounts.User": user}
        assert make_rows(PARENTS + FILES, made) == {}
        others.update({label: made[label] for label in FILES})

    with enabled_encryption(), stand_in(monkeypatch):
        user, source = make_user("taken-key"), make_space("taken-key")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, {"private": "versioned", "public_image": "versioned"})
            if has_file:
                for row in others.values():
                    memory_objects["private"][row.object_key] = b"of the other space"
            case.release_non_regenerable_identities()
            materialize_tenant(case.root, case.job, case.carried,
                               target_identity={"name": "Moved", "slug": "taken-key-moved"})
    for label, other in others.items():
        moved = apps.get_model(label)._base_manager.exclude(pk=other.pk).get()
        assert moved.object_key != other.object_key, label
        # The moved row reaches its own bytes, and the other space keeps exactly what it had.
        assert memory_objects["private"][moved.object_key] == other.object_key.encode(), label
        assert memory_objects["private"].get(other.object_key) == (b"of the other space" if has_file else None), label
        other.refresh_from_db()
