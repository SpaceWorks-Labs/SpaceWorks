"""Every exported model travels: one made-up row each, exported and imported once (B08-r2 F5).

The two faults this lane found (a pointer the insert guard refuses, a label of a deleted card) each stopped
the whole import, and each had passed because no test held a row of that model. The walk goes on after a refusal
and tells all of them at once (`collecting_import`). It runs without PostgreSQL too, where triggers prove nothing.
"""
import hashlib
import json
from pathlib import Path

import pytest
from django.apps import apps

from apps.audit.services import record
from apps.data_export.models import EXPORTED_MODELS
from apps.encryption.preparation import prepare_tenants
from apps.encryption.tenant_preparation import prepare_tenant_key, tenant_key_context
from apps.tenant_migration.admission import export_row_policy
from apps.tenant_migration.archive_envelope import FORMAT_VERSION
from apps.tenant_migration.dependency_order import exported_models_in_dependency_order
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.collecting_import import collect_refusals, import_everything, stand_in
from tests.tenant_migration.made_up_reference_shapes import point_pages_at_drafts
from tests.tenant_migration.made_up_rows import make_rows
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401 - fixture
from tests.tenant_migration.test_insert_order_roundtrip import _corrected_scan, _published_project

# Models no made-up row fits, each with the reason. Teach `made_up_shapes` a kind before adding it here.
_NO_ORGANIZATION = "Belongs to an organization, which is shared by the whole server and never travels with one space."
WITHOUT_A_MADE_UP_ROW = dict.fromkeys(
    ("id_programmes.IdProgramme", "id_programmes.IdProgrammeCard", "id_programmes.IdProgrammeImport"), _NO_ORGANIZATION)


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


# Decision 2374: cleared on arrival, and left out with everything that points at it.
_CLEARED = ("payments.Sponsor", "events.EventSponsor", "events.EventVenueFee")
_PROGRAMME = "id_programmes.IdProgramme"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("linked", [False, True], ids=["no-organization", "organization-linked"])
def test_a_row_of_every_exported_model_survives_a_move(memory_objects, any_source_file, monkeypatch, linked):  # noqa: F811
    made, refused, kept_back = {}, {}, set()
    without = {} if linked else WITHOUT_A_MADE_UP_ROW

    def prepare(space, user, request):
        event = space.events.get()
        made.update({row._meta.label: row for row in (
            space, user, request, event, event.registrations.get(), space.roles.get(slug="member"),
            space.memberships.get(user=user))})
        # Rows sealed by a digest, or naming another row by number, are real ones.
        _published_project(event, user)
        _corrected_scan(event, event.registrations.get(), user)
        organization = apps.get_model("organizations.Organization").objects.create(
            name="Made up", slug="made-up-organization") if linked else None
        for label in _labels():
            if (row := apps.get_model(label)._base_manager.last()) is not None:
                made.setdefault(label, row)
        # Both ways a command holds the keys of the space: tax and payout details take only the second.
        with prepare_tenants((space.pk,)), tenant_key_context(prepare_tenant_key(space.pk)):
            refused.update(make_rows([label for label in _labels() if label not in without], made, organization))
            point_pages_at_drafts(made)
        kept_back.update(label for label, row in made.items() if not export_row_policy(label, row)[0])
        if linked:  # an audit row always travels, so one names the programme that gets no row
            record(user, "id_programme.created", makerspace=space, target=made[_PROGRAMME],
                   meta={"programme_id": made[_PROGRAMME].pk})

    with enabled_encryption(), stand_in(monkeypatch):
        user, source = make_user("every-model"), make_space("every-model")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            # Said before the import, so one run tells both what got no row and what did not travel.
            missing = "\n".join(f"{label}: {why}" for label, why in sorted(refused.items()))
            print(f"Models without a made-up row:\n{missing}")
            # The exporter's own counts are compared with its files, as in a real move (B08-r3 F4).
            Path(case.root, "migration-manifest.json").write_text(json.dumps(
                {"format_version": FORMAT_VERSION, "row_counts": case.manifest["row_counts"]}), encoding="utf-8")
            case.decide_walk_in(user)
            capture_tenant_objects(case.root, source, {"private": "versioned", "public_image": "versioned"})
            case.release_non_regenerable_identities()
            result = import_everything(collect_refusals(monkeypatch), case.root, case.job, case.carried, batch_size=2,
                                       target_identity={"name": "Moved", "slug": "moved-every-model"})
    accounted = set(result.imported) | set(result.resolved) | set(result.dropped)
    # Kinds that the exporter leaves out by a written rule never reach the archive; people are decided one by one.
    assert sorted(set(made) - accounted - kept_back - {"accounts.User"}) == []
    assert apps.get_model("makerspaces.Makerspace").objects.filter(pk=result.target_makerspace_id).exists()
    assert refused == {}, f"Models without a made-up row:\n{missing}"
    if linked:
        assert [label for label in (*_CLEARED, _PROGRAMME) if not made[label].organization_id] == []
        case.job.refresh_from_db()
        links = case.job.materialization_report["organization_links"]
        assert {row["record"] for row in links["cleared"]} == set(_CLEARED)
        assert _PROGRAMME in {row["record"] for row in links["left_out"]}
        history = apps.get_model("audit.AuditLog")._base_manager.filter(
            makerspace_id=result.target_makerspace_id, action="id_programme.created",
            meta__has_key="source_target_provenance")
        assert [row.target_id for row in history] == [""]
        for label in _CLEARED:
            rows = apps.get_model(label)._base_manager.filter(makerspace_id=result.target_makerspace_id)
            assert rows.exists() and not rows.filter(organization__isnull=False).exists()
