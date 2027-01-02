"""Badge and certificate controls backed by real credentials and local bytes."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from uuid import uuid4

from tests.census.adapters.d07_sweep_batch06_events import member, new_event
from tests.census.adapters.d07_sweep_batch15_events import register_guest


DESIGN_PREVIEW = ("badge-design-preview", "POST")
DESIGN = ("badge-design", "POST")
DESK = ("badge-desk-design", "GET")
PRINT = ("badge-print-create", "POST")
PNG = ("certificate-png", "GET")
SAMPLE = ("certificate-issue-sample", "POST")
VALUES = ("certificate-issue-values", "POST")
SIGNATORIES = ("certificate-signatory-candidates", "GET")
REISSUE = ("certificates-reissue", "POST")
REVOKE = ("certificates-revoke", "POST")
BADGES = {DESIGN_PREVIEW, DESIGN, DESK, PRINT}
CASES = BADGES | {PNG, SAMPLE, VALUES, SIGNATORIES, REISSUE, REVOKE}


@contextmanager
def io(case):
    from unittest.mock import Mock, patch

    if case in {PRINT, ("applications-rsvp-on-behalf", "POST")}:
        # 1290 sweep: install only test credential keys and the local print bucket for a real issue/render; backend/apps/events/certificates/print_workflow.py:82-93,177-195 and backend/apps/events/hackathons/admission_rsvp.py:78-93
        from django.test import override_settings
        from tests.census.adapters.d02_family_f import credential_keys
        from tests.census.adapters.d07_sweep_batch02_rows import badge_print_io

        with override_settings(), badge_print_io():
            credential_keys()
            yield
        return

    # 1290 sweep: keep the issued PDF local, then exercise its real checksum and PNG rasterisation; backend/apps/events/certificates/lifecycle.py:31-43 and outputs.py:21-39
    from hashlib import sha256
    from botocore.exceptions import ClientError

    objects = {}
    client = Mock()

    def store(key, content):
        assert content.startswith(b"%PDF-")
        assert objects.setdefault(key, content) == content
        return len(content), sha256(content).hexdigest()

    def fetch(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(objects[Key])}

    client.get_object.side_effect = fetch
    with patch("apps.events.services_certificates.store_immutable_pdf", side_effect=store), \
            patch("apps.events.certificates.outputs._client", return_value=client):
        yield


def badge_control(case, world):
    # 1290 sweep: use a stock-matched layer document, saved revision, and an attended print subject; backend/apps/events/certificates/badge_designs.py:13-65 and print_workflow.py:59-93
    from apps.events.certificates.badge_designs import save_design
    from apps.events.services import mark_attended
    from tests.census.adapters.d02b_chain import at
    from tests.census.adapters.d02_family_f import _fixture

    event = new_event(world, publish=True)
    seed = _fixture("badge_seed")
    design = {"document": seed["document"], "stock": seed["stock"]}
    if case == DESIGN_PREVIEW:
        return {"pk": event.pk}, design, None, event
    command = {"operation_id": str(uuid4()), "expected_version": event.version}
    if case == DESIGN:
        return {"pk": event.pk}, {**design, **command}, None, event
    revision = save_design(event.pk, actor=world.actor, operation_id=uuid4(),
                           expected_version=event.version, **design)
    if case == DESK:
        return {"pk": event.pk}, None, None, revision
    registration = register_guest(world, event)
    with at(event.starts_at + timedelta(minutes=10)):
        registration = mark_attended(registration, actor=world.actor)
    assert registration.status == "attended"
    event.refresh_from_db()
    return {"pk": event.pk}, {**command, "expected_version": event.version, "registration_ids": [registration.pk],
        "template_revision": revision.pk, "stock": revision.stock, "include_photo": False}, None, registration


def control(case, world):
    from apps.events.certificates.commands import change_certificate
    from apps.events.certificates.issuance import reissue
    from apps.events.certificates.lifecycle import render_certificate
    from tests.census.adapters.d02_family_g import _attended

    if case in BADGES:
        return badge_control(case, world)
    event = new_event(world, publish=True)
    bindings = {"pk": event.pk}
    if case == SIGNATORIES:
        # 1290 sweep: search and identify one active account of the selected event's tenant; backend/apps/events/certificates/signatory_views.py:95-116
        candidate = member(world, "signatory")
        return bindings, None, {"q": candidate.username}, candidate

    # 1290 sweep: select an attended subject, and issue the actual artifact for reads and lifecycle commands; backend/apps/events/certificates/issue_views.py:57-122 and commands.py:14-44
    registration = register_guest(world, event)
    event_world = replace(world, objects={"event": event, "registration": registration})
    registration = _attended(event_world)
    if case in {SAMPLE, VALUES}:
        return bindings, {"subject_kind": "registration", "subject_id": registration.pk,
                          "kind": "attendance"}, None, registration
    row = render_certificate(reissue(registration, actor=world.actor))
    assert row.status == "active"
    if case == REISSUE:
        change_certificate(event.pk, row.pk, actor=world.actor, action="revoke", operation_id=uuid4(),
                           expected_version=event.version, reason="staff_revoked")
        row.refresh_from_db()
        event.refresh_from_db()
        assert row.status == "revoked"
    bindings["certificate_id"] = row.pk
    body = None if case == PNG else {"operation_id": str(uuid4()), "expected_version": event.version,
                                   "reason": "staff_revoked"}
    return bindings, body, None, row


def assert_control(case, body, response, witness):
    # 1290 sweep: check the specific design, issued subject, or versioned certificate command result; backend/apps/events/certificates/views.py:60-74,93-104,148-181 and issue_views.py:57-122
    if case in {DESIGN_PREVIEW, PNG, SAMPLE}:
        return  # the existing declared binary witness checks the actual response bytes
    data = response.data
    if case == DESIGN:
        assert data["stock"] == body["stock"] and data["event_version"] == body["expected_version"] + 1
        assert [layer["id"] for layer in data["document"]["layers"]] == [layer["id"] for layer in body["document"]["layers"]]
    elif case == DESK:
        assert (data["id"], data["stock"], data["document"]) == (witness.pk, witness.stock, witness.document)
    elif case == PRINT:
        assert (data["state"], data["row_failures"], data["status_url"]) == (
            "ready", [], f"/api/v1/admin/events/{witness.event_id}/badges/print-jobs/{data['job_id']}/")
    elif case == VALUES:
        assert data["values"]["recipient"] == witness.name
    elif case == SIGNATORIES:
        assert [row["id"] for row in data] == [witness.pk]
    else:
        assert (data["event_id"], data["state"], data["version"]) == (
            witness.event_id, "applied", body["expected_version"] + 1)
        assert (data["id"] == witness.pk) is (case == REVOKE)
