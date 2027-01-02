"""Writer-built local rows for D07 attachments, badges, tax, returns and reimbursements."""
from contextlib import contextmanager
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock, patch
from uuid import uuid4

from tests.census.adapters.d06_runtime import REAL_EVIDENCE


BADGE_PRINT_ROUTES = frozenset({"events-programme-admin-badge-print-detail", "events-programme-admin-badge-print-download"})
APPLICATION_FILE_ROUTE = "admin-membership-request-file"
RETURN_ROUTES = frozenset({"request-return", "guest-admin-request-return"})
REIMBURSEMENT_ROUTES = frozenset({"admin-event-reimbursement-request-decide", "admin-event-reimbursement-claim-review"})


@contextmanager
def badge_print_io():
    # 1290 sweep: keep PDF bytes local while the real writer verifies their size and digest; backend/apps/events/certificates/print_storage.py:20-48
    from apps.events.certificates import print_storage

    objects = {}
    client = Mock()

    def put(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert ContentType == "application/pdf" and IfNoneMatch == "*" and Key not in objects
        assert Body.startswith(b"%PDF-")
        objects[Key] = Body

    def get(*, Bucket, Key):
        return {"Body": BytesIO(objects[Key])}

    client.put_object.side_effect = put
    client.get_object.side_effect = get
    with patch.object(print_storage, "_client", return_value=client):
        yield


def badge_print_job(operation, world):
    # 1290 sweep: bind a real issued credential and rendered print job for the local event; backend/apps/events/certificates/views.py:77-84,106-125
    if operation.bare_name not in BADGE_PRINT_ROUTES:
        return {}
    from apps.events.certificates import badge_designs, print_workflow
    from apps.encryption.events_admission import strict_scope
    from apps.events import event_authority
    from apps.events.event_permissions import CHECK_IN
    from apps.events.models import Event
    from django.test import override_settings
    from tests.census.adapters.d02_family_f import _fixture, credential_keys
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import make_member, register

    event = local_row(Event, world)
    member = make_member(world.space, username="d07-print-attendee")
    registration = register(event, member, status="attended")
    seed = _fixture("badge_seed")
    with override_settings():
        credential_keys()
        event.refresh_from_db()
        revision = badge_designs.save_design(event.pk, actor=world.actor, document=seed["document"], stock=seed["stock"],
                                              operation_id=uuid4(), expected_version=event.version)
        event.refresh_from_db()
        job = print_workflow.create(event.pk, actor=world.actor, operation_id=uuid4(), expected_version=event.version,
                                    registration_ids=[registration.pk], template_revision=revision.pk, stock=seed["stock"])
        # 1273 lane 5: render reads each registration's private name (fields_digest); the HTTP view does that inside its request
        # read admission, which the staff authority check publishes (event_authority.require -> authority_read).
        with strict_scope(fresh=True, request=True):
            event_authority.get_event(world.actor, event.pk, CHECK_IN)
            job = print_workflow.render(job, actor=world.actor)
    assert job.state == "ready"
    world.objects["d07_badge_print_job"] = job
    return {"pk": event.pk, "job_id": job.pk}


@contextmanager
def application_file_io():
    # 1290 sweep: stage real PNG bytes and use the signing seam only at object storage; backend/apps/makerspaces/application_files.py:121-163 and application_files_serve.py:17-32
    from pytest import MonkeyPatch
    from tests.makerspaces.test_application_files_989 import Store

    with MonkeyPatch.context() as monkeypatch:
        yield Store().install(monkeypatch)


def application_file(world, store):
    # 1290 sweep: attach the finished upload to its own request via the normal join workflow; backend/apps/admin_api/views_member_request_files.py:34-47 and backend/apps/makerspaces/application_files_attach.py:63-83
    from apps.makerspaces.membership_admission_settings import update_settings
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.makerspaces.test_application_files_989 import SCHEMA, apply, upload, user

    with boundary_tenant_write(world.space.pk):
        update_settings(world.actor, world.space, {"join_mode": "approval", "application_schema": SCHEMA})
        applicant = user(f"d07-file-{uuid4().hex[:8]}")
        ref = upload(store, applicant, world.space)
        request = apply(applicant, world.space, ref)
    file = request.files.get(pk=ref["asset_id"], state="attached")
    world.objects.update(d07_application_request=request, d07_application_file=file)
    return {"pk": request.pk, "asset_id": file.pk}


def library_revision(operation, world):
    # 1290 sweep: create a valid immutable revision using the certificate library writer; backend/apps/events/certificates/library.py:63-93
    if operation.bare_name != "events-programme-tenant-admin-revisions-detail":
        return {}
    from apps.events.certificates import library
    from apps.events.certificates.library_models import EventCertificateLibraryRevision
    from tests.census.adapters.d02_family_f import _fixture

    result = library.save(world.space.pk, actor=world.actor, operation_id=uuid4(), expected_version=0,
                          name="D07 workshop certificate", parameters=_fixture("seed")["document"])
    revision = EventCertificateLibraryRevision.objects.get(pk=result["revision_id"], template_id=result["id"])
    world.objects["d07_certificate_library_revision"] = revision
    return {"template_id": revision.template_id, "revision_id": revision.pk}


def gst_policy(operation, world):
    # 1290 sweep: enable the renderer's GST mode using the validated tax settings model; backend/apps/payments/views_tax.py:142-158 and tax/models_tax.py:70-85
    if (operation.bare_name, operation.method) != ("billing-tax-gstr1-json", "GET"):
        return {}
    from apps.payments.tax.models_tax import MakerspaceTaxSettings
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(world.space.pk):
        MakerspaceTaxSettings.objects.update_or_create(makerspace=world.space, defaults={
            "mode": MakerspaceTaxSettings.Mode.GST_INDIA, "gstin": "27AAPFU0939F1ZV"})
    return {}


def reimbursement_command(world, name):
    # 1290 sweep: review an actual submitted claim or decide a fresh request with the live pool version; backend/apps/event_reimbursements/views_admin.py:50-56,79-88 and award_workflow.py:48-67
    from apps.event_reimbursements import claim_workflow
    from tests.census.adapters import d02b_chain as chain
    from tests.census.adapters.d02b_requests import second_request
    from tests.census.adapters.d02b_values import request_decide

    if name == "admin-event-reimbursement-request-decide":
        request = second_request(world)
        return {"pk": request.event_id, "request_id": request.pk}, request_decide(world)

    chain.attended(world)
    claim = chain.drafted(world)
    with chain.boundary(world), chain.at(claim.event.ends_at + timedelta(days=1)):
        claim_workflow.submit(event_id=claim.event_id, actor=claim.member,
                              request=chain.session(claim.member, surface="member"),
                              data=chain.cmd(claim.version, current_revision=None))
    claim.refresh_from_db()
    return {"pk": claim.event_id, "claim_id": claim.pk}, {
        "mode": "recommend", "expected_version": claim.version, "claim_revision_id": claim.current_revision_id,
        "recommendation": "approve", "reason_code": "approved"}


@contextmanager
def return_evidence_io():
    # 1290 sweep: let the real evidence validator read staged and promoted PNG bytes from a local bucket; backend/apps/evidence/storage.py:181-237 and finalization.py:22-61
    from botocore.exceptions import ClientError
    from apps.evidence import storage
    objects = {}
    client = Mock()

    def head(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "HeadObject")
        return {"ContentLength": len(objects[Key]), "ETag": '"d07-evidence"'}

    def get(*, Bucket, Key, IfMatch):
        assert IfMatch == '"d07-evidence"'
        return {"Body": BytesIO(objects[Key])}

    def copy(source, target):
        assert source == storage.staging_key(target) and target not in objects
        objects[target] = objects[source]

    client.head_object.side_effect = head
    client.get_object.side_effect = get
    # 1290 sweep: keep the GET signer and staged-key HEAD at the same provider seam; backend/apps/evidence/views.py:162-200 and storage.py:239-264
    client.generate_presigned_url.side_effect = (
        lambda operation, *, Params, ExpiresIn: f"https://signed.example/{Params['Key']}?ttl={ExpiresIn}"
    )
    from apps.evidence import views

    with patch.object(views, "object_exists", REAL_EVIDENCE["object_exists"]), \
            patch.multiple(storage, _client=lambda: client, _public_client=lambda: client, copy_object=copy,
                        delete_object=lambda key: objects.pop(key, None) is not None,
                        validate_evidence_object=REAL_EVIDENCE["validate_evidence_object"]):
        yield objects


def stage_evidence(world, objects, kind):
    # 1290 sweep: share the real issue/return presign with the evidence read control; backend/apps/evidence/services_upload.py:48-96 and views.py:162-200
    from apps.evidence import storage
    from apps.evidence.models import EvidencePhoto
    from apps.evidence.services_upload import issue_upload
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()

    def presign(key, content_type, *, max_bytes, exact_bytes):
        assert content_type == "image/png" and exact_bytes == len(data) <= max_bytes
        staged = storage.staging_key(key)
        objects[staged] = data
        return {"url": "https://storage.example.test/" + staged}

    row, _ = issue_upload(world.space, actor=world.actor, evidence_type=kind, content_type="image/png",
                          size_bytes=len(data), consumption_state=EvidencePhoto.ConsumptionState.UNCONSUMED,
                          presigner=presign)
    return row


def return_command(world, objects):
    # 1290 sweep: submit, accept, scan a box and issue through the real workflow before returning one counted item; backend/apps/hardware_requests/handover_workflow.py:37-80,91-145 and return_workflow.py:34-78
    from apps.evidence.models import EvidencePhoto
    from apps.hardware_requests import workflow
    from apps.hardware_requests.request_workflow import RequesterSnapshot
    from apps.inventory.models import InventoryProduct
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.events.checkin_helpers import make_member
    from tests.return_helpers import check_in_borrower, make_box, return_payload

    with boundary_tenant_write(world.space.pk):
        product = InventoryProduct.objects.create(makerspace=world.space, name="D07 return item", is_public=True,
                                                  total_quantity=1, available_quantity=1)
        member = make_member(world.space, username="d07-return-borrower")
        box = make_box(world.space)
        loan = workflow.submit_request(world.space, [{"product": product, "quantity": 1}],
            requester_principal=member, audit_actor=member,
            contact_snapshot=RequesterSnapshot(member.username, member.display_name, member.email, member.phone))
        loan = workflow.accept_request(world.actor, loan)
        loan = workflow.assign_box(world.actor, loan, box.code)
        check_in_borrower(world.space, member)
        loan = workflow.issue_request(world.actor, loan, stage_evidence(world, objects, EvidencePhoto.EvidenceType.ISSUE).pk)
        photo = stage_evidence(world, objects, EvidencePhoto.EvidenceType.RETURN)
    world.objects.update(d07_return_loan=loan, d07_return_photo=photo)
    return {"pk": loan.pk}, return_payload(loan, photo)


def assert_control(operation, response, world):
    """Tie the returned projection to the specific state constructed for this control."""
    name, method = operation.bare_name, operation.method
    data = getattr(response, "data", None)
    if name == APPLICATION_FILE_ROUTE:
        # 1290 sweep: prove that the link signs the attached final object; backend/apps/makerspaces/application_files_serve.py:17-32
        row = world.objects["d07_application_file"]
        assert (data["content_type"], data["size_bytes"]) == ("image/png", row.actual_bytes)
        assert data["url"].startswith(f"https://signed.example/{row.object_key}?ttl=")
    elif name == "events-programme-admin-badge-print-detail":
        # 1290 sweep: witness the ready job bound to this event, including an empty failure list; backend/apps/events/certificates/views.py:85-90
        assert (data["job_id"], data["state"], data["row_failures"]) == (world.objects["d07_badge_print_job"].pk, "ready", [])
    elif name in RETURN_ROUTES:
        # 1290 sweep: verify the returned request and its final state; backend/apps/hardware_requests/handover_views.py:104-113
        assert (data["id"], data["status"]) == (world.objects["d07_return_loan"].pk, "returned")
    elif name == "events-programme-admin-certificates-bulk":
        # 1290 sweep: confirm the batch includes the selected attendee; backend/apps/events/certificates/batches.py:154-158
        assert (data["state"], data["total"]) == ("queued", 1)
    elif name == "admin-event-stage-form-activate":
        # 1290 sweep: preview the participant actually admitted by the form trigger; backend/apps/events/staged_forms/stage_workflow.py:188-199
        assert data == {"preview": True, "eligible_participant_ids": [world.actor.pk]}
    elif name == "admin-card-design-csv-merge":
        # 1290 sweep: prove the declared report parsed and previewed one submitted row; backend/apps/card_designs/views_library.py:79-84
        assert (data["columns"], data["rows"], data["unknown_columns"]) == (["name", "role"], 1, [])
        assert len(data["preview"]) == 1
    elif name == "billing-tax-gstr1-json":
        # 1290 sweep: confirm the GSTIN and requested filing month in the export header; backend/apps/payments/views_tax.py:148-158
        assert (data["gstin"], data["fp"]) == ("27AAPFU0939F1ZV", "012026")
    elif (name, method) == ("machine-material-detail", "PATCH"):
        # 1290 sweep: verify the update returns the requested colour change; backend/apps/machines/views_materials.py:215-230
        assert data["colours"] == ["Census Blue"]


BUILDERS = (library_revision, gst_policy)
