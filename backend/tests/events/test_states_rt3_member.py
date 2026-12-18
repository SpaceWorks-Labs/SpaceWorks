"""REG-TRIAGE-3 event state coverage for member certificate and stage-file writes."""

from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events.certificates.signatory_commands import save_signatory, set_approval_required
from apps.events.models import Event, EventAttendanceCertificate, EventCommandReceipt
from apps.events.services_certificate_templates import save_template
from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
from tests.events.collab_helpers import client_for
from tests.events.staged_forms.conftest import stage_env  # noqa: F401
from tests.events.staged_forms.test_stage_file_tenancy_ef2 import _client, _reserve
from tests.events.staged_forms.test_uploads import stage_upload  # noqa: F401
from tests.idcards_best.certs.test_c4_signatories import _world, signed_document
from tests.idcards_best.certs.test_c7_c10_outputs import _rendered

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]

STATES = ["published", "completed", "cancelled"]


@pytest.mark.parametrize("status", STATES)
def test_signatory_approves_certificate_design_by_event_state(status):
    space, event, staff, director = _world("rt3-approval")
    signatory = save_signatory(event, actor=staff, slot=1, name="Dr Director", title="Director", member_id=director.pk)
    set_approval_required(event, actor=staff, required=True)
    revision = save_template(event, actor=staff, parameters=signed_document())
    Event.objects.filter(pk=event.pk).update(status=status)
    approvals = signatory.approvals.filter(template_revision=revision)
    assert not approvals.exists()

    response = client_for(director).post(
        reverse("events-programme-member-certificate-approve",
                kwargs={"makerspace_id": space.pk, "signatory_id": signatory.pk}),
        {"template_revision_id": revision.pk},
        format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    approval = approvals.get()
    assert approval.pk == response.data["id"]
    assert (approval.approved_by_id, approval.signatory_version) == (director.pk, signatory.version)
    assert approval.approved_at is not None


@pytest.mark.parametrize("status", STATES)
def test_holder_controls_certificate_name_visibility_by_event_state(status):
    space, event, member, certificate = _rendered("rt3-holder-name")
    Event.objects.filter(pk=event.pk).update(status=status)
    if status == "cancelled":
        # Match the revocation recorded for an active certificate by event cancellation.
        EventAttendanceCertificate.objects.filter(pk=certificate.pk).update(
            status=EventAttendanceCertificate.Status.REVOKED,
            revoked_at=timezone.now(),
            revocation_reason=EventAttendanceCertificate.RevocationReason.EVENT_CANCELLED,
        )
        certificate.refresh_from_db()
    assert certificate.holder_name_public is False
    before = (certificate.status, certificate.sha256, certificate.revoked_at, certificate.revocation_reason)

    response = client_for(member).post(
        reverse("events-programme-member-certificate-holder-name",
                kwargs={"makerspace_id": space.pk, "pk": certificate.pk}),
        {"show": True},
        format="json",
    )

    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    assert response.data["holder_name_public"] is True
    certificate.refresh_from_db()
    assert certificate.holder_name_public is True
    assert (certificate.status, certificate.sha256, certificate.revoked_at, certificate.revocation_reason) == before


@pytest.fixture
def reserved_stage_file(stage_upload):  # noqa: F811
    env, form, assignment, _signed = stage_upload
    client = _client(env.owner)
    reserved = _reserve(client, env, form, assignment)
    assert reserved.status_code == 201, reserved.data
    asset = StageFormAsset.objects.get(pk=reserved.data["asset_id"])
    cleanup = StageFileCleanup.objects.get(source_asset_id=asset.pk)
    assert (asset.state, asset.expired_at) == ("initiated", None)
    kwargs = {"makerspace_id": env.space.pk, "pk": env.event.pk, "stage_form_id": form.pk, "asset_id": asset.pk}
    return client, kwargs, asset, cleanup


def _asset_state(asset):
    return asset.state, asset.version, asset.generation, asset.expired_at


def _cleanup_schedule(cleanup):
    return cleanup.not_before, cleanup.next_attempt_at


def _assert_cancelled_file_command(response, asset, cleanup, operation_id):
    assert (response.status_code, response.data["code"]) == (409, "event_cancelled"), response.data
    current = StageFormAsset.objects.get(pk=asset.pk)
    assert _asset_state(current) == _asset_state(asset)
    assert _cleanup_schedule(StageFileCleanup.objects.get(pk=cleanup.pk)) == _cleanup_schedule(cleanup)
    assert not EventCommandReceipt.objects.filter(event_id=asset.event_id, operation_uuid=operation_id).exists()


@pytest.mark.parametrize("status", STATES)
def test_member_completes_stage_file_upload_by_event_state(reserved_stage_file, status):
    client, kwargs, asset, cleanup = reserved_stage_file
    Event.objects.filter(pk=asset.event_id).update(status=status)
    operation_id = str(uuid4())

    response = client.post(
        reverse("member-event-stage-file-complete", kwargs=kwargs),
        {"operation_id": operation_id, "expected_version": asset.version, "generation": asset.generation},
        format="json",
        HTTP_IDEMPOTENCY_KEY=operation_id,
    )

    if status == "cancelled":
        _assert_cancelled_file_command(response, asset, cleanup, operation_id)
    else:
        assert (response.status_code, response.data.get("code")) == (202, None), response.data
        assert response.data == {"id": asset.pk, "asset_id": asset.pk, "state": "uploaded", "version": asset.version + 1}
        current = StageFormAsset.objects.get(pk=asset.pk)
        assert _asset_state(current) == ("uploaded", asset.version + 1, asset.generation, None)


@pytest.mark.parametrize("status", STATES)
def test_member_deletes_stage_file_by_event_state(reserved_stage_file, status):
    client, kwargs, asset, cleanup = reserved_stage_file
    Event.objects.filter(pk=asset.event_id).update(status=status)
    operation_id = str(uuid4())

    response = client.delete(
        reverse("member-event-stage-file-detail", kwargs=kwargs),
        {"operation_id": operation_id, "expected_version": asset.version},
        format="json",
        HTTP_IDEMPOTENCY_KEY=operation_id,
    )

    if status == "cancelled":
        _assert_cancelled_file_command(response, asset, cleanup, operation_id)
    else:
        assert (response.status_code, response.data.get("code")) == (200, None), response.data
        assert response.data == {"id": asset.pk, "asset_id": asset.pk, "state": "expired", "version": asset.version + 1}
        current = StageFormAsset.objects.get(pk=asset.pk)
        assert current.expired_at is not None
        assert _asset_state(current) == ("expired", asset.version + 1, asset.generation, current.expired_at)
        cleanup.refresh_from_db()
        assert _cleanup_schedule(cleanup) == (current.expired_at, current.expired_at)
