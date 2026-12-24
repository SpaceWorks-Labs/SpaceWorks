"""Every exported model travels: one made-up row each, exported and imported once (B08-r2 F5).

The two faults this lane found (a pointer the insert guard refuses, a label of a deleted card) each stopped
the whole import, and each had passed because no test held a row of that model. Needs PostgreSQL 16.
"""
import hashlib
from pathlib import Path

import pytest
from django.apps import apps

from apps.data_export.models import EXPORTED_MODELS
from apps.encryption.preparation import prepare_tenants
from apps.tenant_migration.dependency_order import exported_models_in_dependency_order
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.made_up_rows import make_rows
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture
from tests.tenant_migration.test_insert_order_roundtrip import _corrected_scan, _published_project

# Models no made-up row fits, each with the test that carries a real one. The first PostgreSQL run
# names every model that is missing here; add it with a reason, or teach `made_up_rows` its shape.
WITHOUT_A_MADE_UP_ROW = {}


def _labels():
    return [model._meta.label for model in exported_models_in_dependency_order(apps)]


def test_the_walk_covers_every_exported_model():
    assert set(_labels()) == set(EXPORTED_MODELS)
    assert set(WITHOUT_A_MADE_UP_ROW) <= set(EXPORTED_MODELS)


@pytest.fixture
def any_source_file(monkeypatch):
    """Whatever key a made-up row holds, the source has a file under it."""
    def download(_bucket, key, destination, **_kwargs):
        data = key.encode()
        Path(destination).parent.mkdir(parents=True, exist_ok=True)
        Path(destination).write_bytes(data)
        return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "version_id": "1",
                "content_type": "application/octet-stream"}

    monkeypatch.setattr("apps.backup.storage.download_object", download)
    monkeypatch.setattr("apps.backup.storage.assert_object_absent", lambda *_args: None)


@pytest.mark.django_db(transaction=True)
def test_a_row_of_every_exported_model_survives_a_move(memory_objects, any_source_file):  # noqa: F811
    made, refused = {}, {}

    def prepare(space, user, request):
        event = space.events.get()
        made.update({row._meta.label: row for row in (
            space, user, request, event, event.registrations.get(), space.roles.get(slug="member"),
            space.memberships.get(user=user))})
        # Rows sealed by a digest, or naming another row by number, are real ones.
        _published_project(event, user)
        _corrected_scan(event, event.registrations.get(), user)
        for model in apps.get_app_config("events").get_models():
            if model._meta.label in EXPORTED_MODELS and (row := model._base_manager.last()) is not None:
                made.setdefault(model._meta.label, row)
        with prepare_tenants((space.pk,)):
            refused.update(make_rows([label for label in _labels() if label not in WITHOUT_A_MADE_UP_ROW], made))

    with enabled_encryption():
        user, source = make_user("every-model"), make_space("every-model")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            assert refused == {}, "Models without a made-up row:\n" + "\n".join(
                f"{label}: {why}" for label, why in sorted(refused.items()))
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, {"private": "versioned", "public_image": "versioned"})
            case.release_non_regenerable_identities()
            result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                        target_identity={"name": "Moved", "slug": "moved-every-model"})
    accounted = set(result.imported) | set(result.resolved) | set(result.dropped)
    assert sorted(set(made) - accounted - {"accounts.User"}) == []  # people are decided one by one
    assert apps.get_model("makerspaces.Makerspace").objects.filter(pk=result.target_makerspace_id).exists()
