"""A whole move with one cancelled upload, one stuck in checking and one normal (F66, B1, decisions 2468, 2470).

Export, import, verification, cutover, a backup of the destination with nothing missing, and a second move.
Needs PostgreSQL 16, MinIO and age. Source and target are the same test database, as in the other round trips.
"""
import uuid
from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone

from apps.accounts.models import User
from apps.backup import storage
from apps.backup.lost_files import files_missing
from apps.encryption.preparation import prepare_tenants
from apps.events.models import Event
from apps.evidence.models import EvidencePhoto
from apps.makerspaces.models import Makerspace
from apps.payments.event_payouts.attachment_models import FinanceAttachment
from apps.tenant_migration import preflight
from apps.tenant_migration.materialization import materialize_tenant
from apps.tenant_migration.object_export import capture_tenant_objects
from tests.backup.test_space_restore_flow import _backup, restore_keys  # noqa: F401 - fixture
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case
from tests.tenant_migration.test_creator_portability_roundtrip import activate
from tests.tenant_migration.test_move_actor_marker_roundtrip_2445 import _second_move

pytestmark = pytest.mark.django_db(transaction=True)
MODES = {"private": "quiesced", "public_image": "quiesced"}
PHOTO = b"the-normal-photo"


def _move(case, space, slug):
    capture_tenant_objects(case.root, space, MODES)
    case.release_non_regenerable_identities()
    result = materialize_tenant(case.root, case.job, case.carried, batch_size=2,
                                target_identity={"name": slug, "slug": slug})
    target = Makerspace.objects.get(pk=result.target_makerspace_id)
    activate(case, target)  # the cutover verifies the imported objects once more
    case.job.refresh_from_db()
    return target


def _photos(space):
    """``(settled without a file, with a file)`` of the two photos that moved."""
    rows = list(EvidencePhoto.objects.filter(makerspace=space).select_related("object_retention_state"))
    assert len(rows) == 2
    empty = [row for row in rows if getattr(row, "object_retention_state", None) is not None]
    full = [row for row in rows if row not in empty]
    assert len(empty) == 1 and len(full) == 1
    return empty[0], full[0]


def _bytes(key):
    return storage.client().get_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=key)["Body"].read()


def _assert_arrived(space):
    cancelled, normal = _photos(space)
    assert cancelled.object_retention_state.status == "unusable"
    assert cancelled.object_retention_state.last_error == "never_uploaded"
    assert _bytes(normal.object_key) == PHOTO


def test_a_move_with_a_cancelled_a_stuck_and_a_normal_upload(restore_keys):  # noqa: F811
    seeded = {}

    def prepare(space, user, _request):
        tag = uuid.uuid4().hex
        EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", uploaded_by=user,
                                     object_key=f"evidence/walk/{tag}-cancelled.jpg", consumption_state="unconsumed")
        normal = EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", uploaded_by=user,
                                              object_key=f"evidence/walk/{tag}-normal.jpg",
                                              consumption_state="consumed")
        storage.client().put_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=normal.object_key, Body=PHOTO)
        event = Event.objects.get(makerspace=space)
        with prepare_tenants((space.pk,)):
            stuck = FinanceAttachment.objects.create(
                makerspace=space, event=event, event_id_snapshot=event.pk, event_title_snapshot=event.title,
                owner_member=user, purpose="reimbursement_receipt", binding_kind="claim", binding_uuid=uuid.uuid4(),
                question_id="receipt", state="uploaded", expected_bytes=10, declared_mime="application/pdf",
                original_filename="jane-doe-receipt.pdf", staging_key=f"finance/staging/{tag}",
                object_key=f"finance/final/{tag}", scanner_policy="test", retention_policy_revision=1,
                retention_days_snapshot=30)
        with pytest.raises(preflight.SourcePreflightError, match="still being checked"):
            preflight.check_server_can_move(space)
        FinanceAttachment.objects.filter(pk=stuck.pk).update(created_at=timezone.now() - timedelta(hours=25))
        preflight.check_server_can_move(space)  # stuck for more than a day: it does not block the move
        seeded.update(stuck=stuck.pk, event=event.pk)

    with enabled_encryption():
        root = User.objects.create_superuser("walk-root", email="root@walk.test", password="x" * 20)
        user, source = make_user("walk-mover"), make_space("walk-source")
        with portable_import_case(source, user, prepare_source=prepare) as case:
            case.decide_walk_in(user)
            first = _move(case, source, "walk-first")
            report = case.job.materialization_report
        _assert_arrived(first)
        assert report["uploads_not_moved"] == [{"kind": "reimbursement file", "record": seeded["stuck"],
                                                "event": seeded["event"], "form": None, "entry": None}]
        assert "jane-doe" not in str(report)
        moved = FinanceAttachment.objects.get(makerspace=first)
        assert (moved.state, moved.error_code) == ("failed", "upload_not_portable")

        archive = _backup(first, root)
        assert files_missing(archive.manifest) == 0, archive.manifest["storage"].get("not_captured")

        with _second_move(first, make_user("walk-second-mover")) as again:
            second = _move(again, first, "walk-second")
        _assert_arrived(second)
        assert files_missing(_backup(second, root).manifest) == 0
