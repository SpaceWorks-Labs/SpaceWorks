"""Staff console regressions for event, settings, money and file contracts."""
import json
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from apps.payments.models import Payment, Refund, RefundCase, Sponsor
from tests.accounts.account_factories import make_staff
from tests.events.judging_world_cx11a_a2 import assignment, judge_role, open_round
from tests.events.route_helpers_cx11a_a2 import command, model, send, staff_world
from tests.events.stage_owner_support_r33_cx11a import (  # noqa: F401
    command_body, request, stage_env, stage_owner_world, stage_upload,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.return_helpers import authenticated_client, make_member, make_user

pytestmark = pytest.mark.django_db


def exact(response, status, code=None):
    assert response_pair(response) == (status, code), getattr(response, "data", None)
    return getattr(response, "data", None)


def test_fundraising_can_search_every_local_sponsor_event_and_resolve_charge_title():
    from tests.l18_local.helpers import setup, switch

    space, _, _ = setup("fx-s-sponsor", "finance.sponsors")
    other, _, _ = setup("fx-s-sponsor-away", "finance.sponsors")
    switch(space, "charges.enabled", "charges.donations")
    space.enabled_modules = [key for key in space.enabled_modules if key != "payments"]
    space.save(update_fields=["enabled_modules"])
    actor = make_staff(space, username="fx-s-fundraising", role_slug="fundraising")
    assert not rbac.can(actor, rbac.Action.MANAGE_EVENTS, space.pk)
    sponsor = Sponsor.objects.create(makerspace=space, name="Local sponsor")
    foreign = Sponsor.objects.create(makerspace=other, name="Foreign sponsor")
    now = timezone.now()
    upcoming = [Event.objects.create(makerspace=space, title=f"Upcoming {day}",
                                    starts_at=now + timedelta(days=day), ends_at=now + timedelta(days=day, hours=1))
                for day in range(1, 26)]
    Event.objects.create(makerspace=space, title="Past workshop", starts_at=now - timedelta(days=1), ends_at=now)
    Event.objects.create(makerspace=other, title="Upcoming 25", starts_at=now, ends_at=now + timedelta(hours=1))
    client = authenticated_client(actor)
    route = "admin-sponsor-charge-event-options"
    url = reverse(route, args=[space.pk, sponsor.pk])
    first = exact(client.get(url), 200)
    assert first["count"] == 26 and first["next"]
    assert [row["id"] for row in first["results"]] == [event.pk for event in upcoming[:24]]
    second = exact(client.get(url, {"page": 2}), 200)
    assert [row["title"] for row in second["results"]] == ["Upcoming 25", "Past workshop"]
    assert second["next"] is None
    searched = exact(client.get(url, {"q": "Upcoming 25"}), 200)
    assert searched["count"] == 1 and [row["id"] for row in searched["results"]] == [upcoming[-1].pk]
    exact(client.get(reverse(route, args=[space.pk, foreign.pk])), 404, "not_found")

    charge_url = reverse("admin-sponsor-charges", args=[space.pk, sponsor.pk])
    charge = exact(client.post(charge_url, {"amount": "10.00", "event_id": upcoming[-1].pk}, format="json"), 201)
    assert exact(client.get(charge_url), 200)[0]["event_title"] == charge["event_title"] == "Upcoming 25"
    recorded = Payment.objects.get(pk=charge["payment_id"])
    assert (recorded.status, recorded.provider) == (Payment.Status.PENDING, Payment.Provider.UNCLAIMED)


@pytest.mark.parametrize("staged", [True, False])
def test_hidden_triage_restores_the_original_assignment_and_score(staged):
    space, staff, _, rows = staff_world(False)
    project, snapshot = rows["submission"], rows["snapshot"]
    stage = model("SubmissionStage").objects.create(event=rows["event"], position=1, name="Project review",
                                                   deadline=rows["event"].ends_at)
    entry = model("SubmissionStageEntry").objects.create(submission=project, stage=stage,
        current_snapshot=snapshot, submitted_at=timezone.now(), triage="eligible")
    if staged:
        model("SnapshotStage").objects.create(snapshot=snapshot, stage=stage)
    row = assignment(rows, open_round(rows), judge_role(rows), state="scored")
    score = model("JudgeScore").objects.create(event=rows["event"], makerspace=space,
                                               assignment=row, submitted_at=timezone.now(),
                                               criterion_values={"quality": 4})
    url_args = {"pk": rows["event"].pk, "submission_id": project.pk}
    hidden = exact(send(staff, "admin-submissions-triage", url_args,
                        command(project.version, triage="hidden", reason="Temporarily hidden")), 200)
    row.refresh_from_db()
    assert row.state == "invalidated"
    exact(send(staff, "admin-submissions-triage", url_args,
               command(project.version, triage="eligible", reason="Reviewed")), 409, "stale_version")
    restored = exact(send(staff, "admin-submissions-triage", url_args,
                          command(hidden["version"], triage="eligible", reason="Reviewed")), 200)
    row.refresh_from_db()
    entry.refresh_from_db()
    assert (restored["triage"], entry.triage, row.state, row.score.pk) == (
        "eligible", "eligible", "scored", score.pk)
    assert row.score.criterion_values == {"quality": 4}
    assert AuditLog.objects.filter(makerspace=space, action="event.programme.snapshot_judging_restored").count() == 1
    disqualified = exact(send(staff, "admin-submissions-triage", url_args,
                              command(restored["version"], triage="ineligible", reason="Disqualified")), 200)
    exact(send(staff, "admin-submissions-triage", url_args,
               command(disqualified["version"], triage="hidden", reason="Hide")), 409, "invalid_transition")


@pytest.mark.django_db(transaction=True)
def test_organizer_stage_serializer_contract_and_pdf_filename(stage_owner_world, monkeypatch):
    from apps.events.staged_forms.projections import detail
    from apps.events.staged_forms.serializers import StageResponseDetailSerializer
    from tests.events.stage_owner_support_r33_cx11a import encrypted

    world = stage_owner_world
    body = command_body(world, "response-submit")
    type(world.asset).objects.filter(pk=world.asset.pk).update(canonical_mime="application/pdf", original_filename="Résumé.pdf")
    exact(request(world, member_client(world.owner, False), "response-submit", body=body), 200)
    world.response.refresh_from_db()
    actor = world.env.manager
    client = client_for(actor, world.space, False)
    detail_url = reverse("admin-event-stage-response-detail", args=[world.event.pk, world.response.pk])
    payload = exact(client.get(detail_url), 200)
    assert payload == StageResponseDetailSerializer(detail(actor=actor, response=world.response)).data

    file = payload["answers"]["answers"][0]["value"][0]
    path = reverse("admin-event-stage-file-download", args=[world.event.pk, world.asset.pk]) + "?response_revision=1"
    assert file == {"download_url": path, "mime": "application/pdf", "bytes": 128}
    # Normalize generated identities and timestamps. The Vitest drawer renders this same wire payload.
    normalized = json.loads(json.dumps(payload))
    normalized.update(event_id=41, stage_form_id=42, assignment_id=43, response_id=44, response_version=2,
                      submitted_at="2026-01-01T00:00:00Z")
    normalized["form"]["form_id"] = normalized["answers"]["form_id"] = "00000000-0000-0000-0000-000000000001"
    normalized["answers"]["answers"][0]["value"][0]["download_url"] = (
        "/api/v1/admin/events/41/stage-files/91/download/?response_revision=1")
    fixture = (Path(__file__).resolve().parents[3] / "frontend/src/features/staff/eventStageForms/"
               "StageResponseDetail.contract.json")
    assert normalized == json.loads(fixture.read_text(encoding="utf-8"))

    monkeypatch.setattr("apps.events.staged_forms.storage.storage", lambda: SimpleNamespace(
        bucket="test-private", read_range=lambda locator, *, start, length, timeout_seconds: b"x" * length))
    cache.clear()
    downloaded = client.get(path)
    exact(downloaded, 200)
    assert downloaded["Content-Disposition"] == (
        f'attachment; filename="stage-file-{world.asset.pk}.pdf"; filename*=UTF-8\'\'R%C3%A9sum%C3%A9.pdf')
    assert b"".join(downloaded.streaming_content) == b"x" * 128
    with encrypted(world, True):
        encrypted_download = client.get(path)
        exact(encrypted_download, 200)
        assert encrypted_download["Content-Disposition"].endswith("filename*=UTF-8''private-r33.pdf")
    type(world.asset).objects.filter(pk=world.asset.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    exact(client.get(path), 410, "stage_file_expired")


def test_authorized_project_download_exposes_filename_to_the_allowed_frontend(settings, monkeypatch):
    from apps.events.submissions import api_runtime
    from tests.events.test_asset_reads_cx11a_a4 import ready_asset
    from tests.events.test_submission_commands_cx11a_a4 import submission_world

    _, staff, _, rows = submission_world(False)
    asset, data = ready_asset(rows)
    asset.original_filename = "Résumé.pdf"
    asset.save(update_fields=["original_filename"])
    runtime = api_runtime.runtime()
    monkeypatch.setattr(api_runtime, "_runtime", replace(runtime,
        storage_reader=lambda locator, *, start, length, timeout_seconds: data[start:start + length]))
    origin = "http://localhost:5000"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    response = staff.get(reverse("events-programme-admin-assets-download", args=[rows["event"].pk, asset.pk]),
                         HTTP_ORIGIN=origin)
    exact(response, 200)
    assert response["Access-Control-Allow-Origin"] == origin
    assert "content-disposition" in response["Access-Control-Expose-Headers"].lower()
    assert response["Content-Disposition"].endswith("filename*=UTF-8''R%C3%A9sum%C3%A9.pdf")
    assert b"".join(response.streaming_content) == data


def test_feature_delta_rejects_a_stale_version_and_preserves_another_edit():
    from tests.l3_local.helpers import card_space

    space = card_space("fx-s-feature-deltas")
    keys = {"membership.groupings", "membership.staff_cards"}
    space.enabled_features = sorted(set(space.enabled_features) - keys)
    space.save(update_fields=["enabled_features"])
    manager = authenticated_client(make_staff(space, username="fx-s-feature-manager"))
    second = authenticated_client(make_staff(space, username="fx-s-feature-editor"))
    url = reverse("admin-makerspace", args=[space.pk])
    original = exact(manager.get(url), 200)["features_version"]
    assert exact(second.get(url), 200)["features_version"] == original
    first = exact(manager.patch(url, {"expected_features_version": original, "enabled_features_add": ["membership.staff_cards"]},
                                format="json"), 200)
    assert first["features_version"] != original
    edit = {"expected_features_version": original, "enabled_features_add": ["membership.groupings"]}
    exact(second.patch(url, edit, format="json"), 409, "stale_version")
    edit["expected_features_version"] = exact(second.get(url), 200)["features_version"]
    assert keys <= set(exact(second.patch(url, edit, format="json"), 200)["enabled_features"])
    assert AuditLog.objects.filter(makerspace=space, action="makerspace.features_changed").count() == 2


def test_event_loans_return_accepted_and_outstanding_including_damage():
    from tests.events.test_event_loans_passes_privacy import _loan, _space_with_event

    space, event = _space_with_event("fx-s-event-loans")
    loan = _loan(space, event, make_user("fx-s-borrower"))
    type(loan).objects.filter(pk=loan.pk).update(status=HardwareRequest.Status.PARTIALLY_RETURNED)
    loan.items.update(requested_quantity=7, accepted_quantity=5, issued_quantity=5, returned_quantity=2, damaged_quantity=1)
    staff = make_staff(space, username="fx-s-loan-events", role_slug="event_manager")
    result = exact(authenticated_client(staff).get(reverse("admin-event-loans", args=[event.pk])), 200)
    row = result["results"][0]
    assert (row["request_id"], row["status"]) == (loan.pk, "partially_returned")
    assert row["items"] == [{"product_name": loan.items.get().product.name, "requested": 7,
                             "accepted": 5, "issued": 5, "returned": 2, "outstanding": 2}]


def test_bulk_refund_requires_membership_choice_and_can_keep_the_active_term(
        monkeypatch, django_capture_on_commit_callbacks):
    from tests.payments.refund_case_helpers import charge, member, paid_event, registration, space_with_currency

    space = space_with_currency("fx-s-bulk-refund")
    borrower = member("fx-s-bulk-borrower", space)
    manager = make_member("fx-s-bulk-manager", space)
    membership = MakerspaceMembership.objects.get(user=borrower, makerspace=space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="monthly", amount=Decimal("20"),
                                         currency="usd")
    now = timezone.now()
    term = MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now - timedelta(days=1),
                                         ends_at=now + timedelta(days=30))
    membership_payment = charge(space, borrower, subject_type=Payment.SubjectType.MEMBERSHIP_TERM_START,
                                subject_id=term.pk, status=Payment.Status.PAID_ONLINE, provider=Payment.Provider.STRIPE)
    attendee = registration(paid_event(space), borrower)
    event_payment = charge(space, borrower, subject_id=attendee.pk, status=Payment.Status.PAID_ONLINE,
                           provider=Payment.Provider.STRIPE)
    cases = [RefundCase.objects.create(payment=payment, kind=RefundCase.Kind.DUE, area=area, reason_code=reason,
                                       due_amount=Decimal("10")) for payment, area, reason in (
        (event_payment, RefundCase.Area.EVENTS, RefundCase.ReasonCode.EVENT_CANCELLED),
        (membership_payment, RefundCase.Area.MEMBERSHIP, RefundCase.ReasonCode.MEMBERSHIP_CANCELLED),
    )]
    client = authenticated_client(manager)
    url = reverse("admin-bulk-refund-cases", args=[space.pk, "approve"])
    assert exact(client.get(reverse("refund-case-list", args=[space.pk])), 200)["bulk_keep_membership"] is True
    dispatch = Mock()
    monkeypatch.setattr("apps.payments.services_refunds.dispatch_refund", dispatch)
    ids = [case.pk for case in cases]
    with django_capture_on_commit_callbacks(execute=True):
        exact(client.post(url, {"ids": ids}, format="json"), 400, "keep_membership_required")
        exact(client.post(url, {"ids": ids}, format="multipart"), 400, "keep_membership_required")
    dispatch.assert_not_called()
    assert RefundCase.objects.filter(pk__in=ids, status=RefundCase.Status.OPEN).count() == 2
    assert not Refund.objects.filter(payment__in=[event_payment, membership_payment]).exists()

    with django_capture_on_commit_callbacks(execute=True):
        approved = exact(client.post(url, {"ids": ids, "keep_membership": True}, format="json"), 200)
    assert approved == {"decided": 2, "ids": ids}
    assert RefundCase.objects.filter(pk__in=ids, status=RefundCase.Status.APPROVED).count() == 2
    assert dispatch.call_count == 2
    term.refresh_from_db()
    assert term.status == MembershipTerm.Status.ACTIVE


@pytest.mark.parametrize("route", ["payment-reconciliation-refund", "payment-reconciliation-refund-offline",
                                  "payment-deposit-release"])
def test_direct_refund_replays_full_balance_and_rejects_changed_payload(route, monkeypatch):
    from tests.payments.test_offline_refunds import cash_deposit, payload
    from tests.payments.test_refunds import FakeStripe, paid_deposit, stripe_space

    online = route == "payment-reconciliation-refund"
    if online:
        space, staff = stripe_space("fx-s-online-replay", monkeypatch, [{"id": "re_fx_s", "status": "succeeded"}])
        payment = paid_deposit(space, staff)
        body = {"amount": "10.00", "reason": "Return payment"}
    else:
        space, staff, payment = cash_deposit("fx-s-offline-replay")
        if route == "payment-deposit-release":
            HardwareRequest.objects.filter(pk=payment.subject_id).update(status=HardwareRequest.Status.RETURNED)
        body = payload("10.00", reference="FX-S-RECEIPT")
        provider = Mock(side_effect=AssertionError("Cash refunds must stay on the ledger."))
        monkeypatch.setattr("apps.payments.services_refunds.get_provider", provider)
    client = authenticated_client(staff)
    url = reverse(route, args=[space.pk, payment.pk])
    header = {"HTTP_IDEMPOTENCY_KEY": str(uuid4())}
    first = exact(client.post(url, body, format="json", **header), 200)
    retry = exact(client.post(url, body, format="json", **header), 200)
    assert first == retry and len(retry["refunds"]) == 1
    exact(client.post(url, {**body, "reason": "Changed refund intent"}, format="json", **header),
          409, "idempotency_key_reused")
    refund = Refund.objects.get(payment=payment)
    assert (refund.pk, refund.status, refund.amount) == (first["refunds"][0]["id"], Refund.Status.SUCCEEDED, Decimal("10"))
    if online:
        assert len(FakeStripe.calls) == 1
    else:
        assert (refund.method, refund.reference) == ("cash", "FX-S-RECEIPT")
        provider.assert_not_called()
    action = "payment.refunded" if online else "payment.refund_recorded"
    assert AuditLog.objects.filter(action=action, makerspace=space, target_id=str(payment.pk)).count() == 1


@pytest.mark.django_db(transaction=True)
def test_profile_photo_signs_alias_as_canonical_jpeg_and_finalizes(monkeypatch):
    from apps.evidence import storage
    from tests.accounts.test_join_d_profile_photo import jpeg_with_exif

    user = User.objects.create_user(username="fx-s-profile", email="fx-s-profile@example.test", password="pw")
    jpeg = jpeg_with_exif()
    objects = {}

    def sign(key, content_type, **kwargs):
        assert (content_type, kwargs["exact_bytes"]) == ("image/jpeg", len(jpeg))
        objects[storage.staging_key(key)] = jpeg
        return {"url": "https://storage.test", "method": "PUT", "headers": {"Content-Type": content_type}}

    monkeypatch.setattr(storage, "presigned_upload", sign)
    monkeypatch.setattr(storage, "object_size", lambda key: len(objects[key]))
    monkeypatch.setattr(storage, "delete_object", lambda key: objects.pop(key, None))
    monkeypatch.setattr(storage, "validate_evidence_object", lambda key: None)
    monkeypatch.setattr("apps.accounts.profile_photo_storage._read", objects.get)
    monkeypatch.setattr("apps.accounts.profile_photo_storage._write", objects.__setitem__)
    monkeypatch.setattr("apps.accounts.profile_photo_storage.photo_url", lambda photo: None)
    client = authenticated_client(user)
    url = reverse("member-profile-photo")
    created = exact(client.post(url, {"content_type": "image/pjpeg", "size": len(jpeg)}, format="json"), 201)
    assert (created["content_type"], created["headers"]["Content-Type"]) == ("image/jpeg", "image/jpeg")
    assert exact(client.put(url, {"object_key": created["object_key"], "consent": True, "consent_version": "2026-12", "consent_locale": "en"}, format="json"), 200)["has_photo"]
    assert list(objects) == [created["object_key"]] and objects[created["object_key"]].startswith(b"\x89PNG")


def test_managed_usage_counts_retained_recordings_and_artifacts_together():
    from apps.devices.models import AdapterArtifact, AdapterWatch
    from apps.managed_hosting.extra_quota_counters_0120 import COUNTERS_0120
    from tests.parity_0120.adapter_api.adapter_case import adapter_case

    case = adapter_case("fx-s-media-usage", caps=("status", "artifact.upload", "media.stream"))
    space, binding = case["space"], case["binding_id"]
    expiry = timezone.now() + timedelta(days=1)
    AdapterArtifact.objects.create(makerspace=space, binding_id=binding, operation_id=uuid4(), kind="timelapse",
        content_type="video/mp4", size_bytes=5, object_key="adapter-artifacts/fx-s", expires_at=expiry, status="ready")
    recording = AdapterWatch.objects.create(makerspace=space, binding_id=binding, expires_at=expiry, record=True,
        recording_expires_at=expiry, recording_key="adapter-recordings/fx-s", recording_size_bytes=12)
    usage = COUNTERS_0120["adapter_media_bytes"]
    assert usage(space) == 17
    type(recording).objects.filter(pk=recording.pk).update(recording_purged_at=timezone.now())
    assert usage(space) == 5


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("trigger", ["role_revoked", "account_restricted"])
def test_failed_staff_card_revocation_audits_and_the_scheduled_sweep_voids_the_pass(settings, monkeypatch, trigger):
    from apps.card_designs import staff_card_hooks, staff_card_services, tokens
    from apps.card_designs.models_wallet import WalletPass
    from apps.card_designs.tasks import resume_card_jobs
    from tests.l3_local.helpers import manager
    from tests.parity_0120.o_b4b.test_staff_cards import _space, _staff, _verify

    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}
    cache.clear()
    space = _space("fx-s-card-retry")
    user, track = _staff(space)
    actor = manager(space)
    card = staff_card_services.issue(actor, track)
    token = tokens.live("staff_card", card).token
    wallet = WalletPass.objects.create(makerspace=space, staff_card=card, platform=WalletPass.Platform.APPLE,
                                       serial="fx-s-wallet", auth_token_digest="a" * 64)
    with monkeypatch.context() as fail:
        fail.setattr(staff_card_services, "revoke_locked", Mock(side_effect=RuntimeError("transient failure")))
        if trigger == "role_revoked":
            revoked = exact(authenticated_client(actor).post(reverse("admin-staff-roles-revoke", args=[space.pk, track.pk]),
                            {"reason": "Access review"}, format="json"), 200)
            assert revoked["status"] == "revoked"
        else:
            # The community REST action refuses staff accounts. Exercise the hook called by the platform action.
            user.access_status = User.AccessStatus.RESTRICTED
            user.save(update_fields=["access_status"])
            staff_card_hooks.after_user_access_changed(actor, user)
            user.refresh_from_db()
            assert user.access_status == User.AccessStatus.RESTRICTED
    card.refresh_from_db()
    wallet.refresh_from_db()
    assert card.revoked_at is None and wallet.voided_at is None
    assert AuditLog.objects.filter(action="staff_card.revoke_failed", actor=actor, makerspace=space,
                                   target_id=str(card.pk)).count() == 1
    assert exact(_verify(token), 200)["valid"] is False

    push = Mock()
    monkeypatch.setattr("apps.card_designs.wallet.service.enqueue_update", push)
    resume_card_jobs()
    card.refresh_from_db()
    wallet.refresh_from_db()
    assert card.revoked_at is not None and wallet.voided_at is not None
    assert tokens.live("staff_card", card) is None
    push.assert_called_once_with("staff_card", card.pk)
    assert AuditLog.objects.filter(action="staff_card.revoked", makerspace=space, target_id=str(card.pk)).count() == 1
