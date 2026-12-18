"""Shared event writers refuse without provisioning or consulting a key broker."""
from uuid import uuid4

import pytest
from django.http import Http404
from rest_framework.views import exception_handler

from apps.events.certificates.batches import run_chunk
from apps.events.certificates.models import CertificateIssueBatch, CertificateIssueBatchItem
from apps.events.services_write_boundary import write_boundary
from apps.events.submissions import moderation
from apps.events.submissions.errors import SubmissionError
from apps.events.website_preparation import prepared_page_write
from apps.makerspaces.guards import SurfaceOff
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_submission_preparation_order_r15_cx11a import (
    submission_world, block_preparation, no_custody,
)
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("entry", ["shared", "website", "triage", "reinstate", "certificate_batch"])
def test_shared_preparing_entrypoints_refuse_before_any_key_call(submission_world, monkeypatch, entry):
    space, event, owner, outsider, _, project, _ = submission_world
    if entry == "shared":
        event = type(event).objects.select_related("makerspace").get(pk=event.pk)
        disable(space, "events")
    elif entry in {"triage", "reinstate", "certificate_batch"}:
        # Pass the still-active cached instance; the preflight must read the DB.
        type(owner).objects.filter(pk=owner.pk).update(is_active=False)
    batch = None
    if entry == "certificate_batch":
        batch = CertificateIssueBatch.objects.create(event=event, actor=owner,
            operation_id=uuid4(), request_sha256="a" * 64)
        CertificateIssueBatchItem.objects.create(batch=batch, subject_kind="registration",
            subject_id=event.registrations.get(member=owner).pk, kind="attendance")
    before = retained(space)
    calls = block_preparation(monkeypatch)

    def invoke():
        if entry == "shared":
            with write_boundary(event, lock_only_tenants=(),
                pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
                actor=owner):
                raise AssertionError("A disabled event must never enter its domain boundary")
        elif entry == "website":
            callback = prepared_page_write(lambda target, *, actor: None)
            callback(event, actor=outsider)
        elif entry == "certificate_batch":
            run_chunk(batch.pk)
        else:
            kwargs = dict(actor=owner, event_id=event.pk, submission_id=project.pk,
                operation_id=str(uuid4()), expected_version=project.version, reason="Reviewed reason")
            if entry == "triage":
                kwargs["triage"] = "eligible"
            getattr(moderation, entry)(**kwargs)

    # 1204: the website outsider is a plain member with no standing, so it gets the missing-id 404.
    expected = {"shared": SurfaceOff, "website": Http404,
        "triage": SubmissionError, "reinstate": SubmissionError, "certificate_batch": Http404}[entry]
    no_custody(space)
    with no_writes(), pytest.raises(expected) as caught:
        invoke()
    if entry in {"certificate_batch", "website"}:
        response = exception_handler(caught.value, {})
        assert (response.status_code, response.data["detail"].code) == (404, "not_found")
    else:
        assert caught.value.status_code == 404
    if entry == "shared":
        assert (str(caught.value.detail["code"]), str(caught.value.detail["module"])) == ("module_disabled", "events")
    elif entry in {"triage", "reinstate"}:
        assert str(caught.value.detail["code"]) == "not_found"
    assert calls == []
    assert retained(space) == before
    no_custody(space)
