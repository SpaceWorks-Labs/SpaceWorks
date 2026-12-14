import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.event_reimbursements.models import ReimbursementClaim
from apps.event_reimbursements.serializers import ReceiptUploadCommand
from apps.events.models import EventOrder, EventPassType
from apps.events.staged_forms.serializers_uploads import StageFileCreateCommand
from apps.events.ticketing import create_ticket
from apps.forms_quiz.models import QuizAttempt
from apps.forms_schema import validate_submission
from apps.forms_schema.sensitive_policy import project_answers
from apps.maker_formats.registry import REGISTRY
from apps.makerspaces.membership_admission_forms import answers_for
from apps.payments.models import Payment, RefundCase
from tests.accounts.test_reauthentication import request as session_request
from tests.event_reimbursements.conftest import cmd, make_world  # noqa: F401
from tests.event_reimbursements.helpers import accepted
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, settle_offline, verified
from tests.events.staged_forms.conftest import stage_env  # noqa: F401
from tests.events.staged_forms.test_uploads import stage_upload  # noqa: F401
from tests.events.test_series_passes import _series
from tests.events.test_type_change import _bought
from tests.forms_quiz.test_quiz_endpoints import create, url, world  # noqa: F401


def post_keyed(client, target, payload):
    key = str(uuid4())
    return client.post(target, {"operation_id": key, **payload}, format="json", HTTP_IDEMPOTENCY_KEY=key)


@pytest.mark.django_db(transaction=True)
def test_stage_file_create_accepts_exact_browser_fields(stage_upload):
    env, form, assignment, signed = stage_upload
    client = APIClient()
    client.force_authenticate(env.owner)
    target = reverse("member-event-stage-file-create", kwargs={
        "makerspace_id": env.space.pk, "pk": env.event.pk, "stage_form_id": form.pk,
    })
    payload = {"expected_version": assignment.version, "expected_response_version": assignment.response.version,
               "question_id": "file", "filename": "stage.png", "size_bytes": 128, "mime": "image/png"}
    assert set(StageFileCreateCommand().fields) == {"operation_id", *payload}
    response = post_keyed(client, target, payload)
    assert response.status_code == 201, response.data
    assert response.data["filename"] == "stage.png"
    assert len(signed) == 1
    stale = post_keyed(client, target, {**payload, "expected_version": 0})
    assert (stale.status_code, stale.data["code"]) == (409, "stale_version")


@pytest.mark.django_db(transaction=True)
def test_receipt_create_accepts_exact_browser_fields(make_world, monkeypatch):
    from apps.events.services_checkin import mark_attended_with_event
    from apps.payments.event_payouts.attachment_uploads import FinanceStorage

    env = make_world()
    award = accepted(env)
    monkeypatch.setattr(timezone, "now", lambda: env.event.starts_at + timedelta(hours=1))
    mark_attended_with_event(award.request.registration, actor=env.manager, source="qr")
    monkeypatch.setattr(timezone, "now", lambda: env.event.ends_at + timedelta(days=1))
    owner = session_request(env.owner, surface="member")
    client = APIClient()
    client.force_authenticate(env.owner, token=owner.auth)
    kwargs = {"makerspace_id": env.space.pk, "pk": env.event.pk}
    data = cmd(lines=[])
    draft = client.put(reverse("member-event-reimbursement-claim", kwargs=kwargs), data, format="json",
                       HTTP_IDEMPOTENCY_KEY=str(data["operation_id"]))
    assert draft.status_code == 200, draft.data
    claim = ReimbursementClaim.objects.get(pk=draft.data["id"])
    monkeypatch.setattr(FinanceStorage, "initialize", lambda self, req: SimpleNamespace(
        method="POST", url="https://uploads.example.test/", fields={"key": req.staging.key},
        expires_at=req.not_after))
    payload = {"expected_version": 0, "claim_uuid": str(claim.uuid), "question_id": "receipt",
               "filename": "receipt.heic", "bytes": 128, "mime": "image/heic"}
    assert set(ReceiptUploadCommand().fields) == {"operation_id", *payload}
    response = post_keyed(client, reverse("member-event-receipt-file-create", kwargs=kwargs), payload)
    assert response.status_code == 201, response.data
    detail = client.get(reverse("member-event-receipt-file-detail", kwargs={**kwargs, "asset_id": response.data["asset_id"]}))
    assert detail.status_code == 200, detail.data
    assert detail.data["filename"] == "receipt.heic"


def test_maker_upload_catalogue_matches_every_backend_extension_and_group():
    path = Path(__file__).resolve().parents[3] / "frontend/src/features/events/programme/makerFormats.ts"
    source = path.read_text(encoding="utf-8")
    groups = json.loads(source.split("export const makerExtensions = ", 1)[1].split(" as const", 1)[0].rstrip().replace(",\n}", "\n}"))
    expected = {}
    for spec in REGISTRY.values():
        expected.setdefault(spec.group, set()).add(spec.extension)
    assert groups == {group: sorted(extensions) for group, extensions in expected.items()}


@pytest.mark.django_db
def test_type_changes_quote_replay_and_refuse_a_second_target(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks)
    target = reverse("member-ticket-change-type", kwargs={
        "makerspace_id": event.makerspace_id, "pk": registration.pk,
    })
    first_type = create_ticket(event, actor=staff, name="VIP", amount=Decimal(25))
    second_type = create_ticket(event, actor=staff, name="Patron", amount=Decimal(30))
    client = client_for(buyer)
    body = {"ticket_type_id": first_type.pk}
    quote = client.post(target, {**body, "preview": True}, format="json")
    assert quote.status_code == 200, quote.data
    assert quote.data["status"] == "quoted" and Decimal(quote.data["difference"]) == Decimal("15")
    assert not EventOrder.objects.filter(kind="type_change").exists()
    body["digest"] = quote.data["digest"]
    key = str(uuid4())
    ordered = client.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert ordered.status_code == 200, ordered.data
    for response in (client.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key),
                     client.post(target, body, format="json"), client.post(target, {"preview": True}, format="json")):
        assert response.status_code == 200, response.data
        assert response.data["order"]["id"] == ordered.data["order"]["id"]
    conflict = client.post(target, {"ticket_type_id": second_type.pk}, format="json")
    assert (conflict.status_code, conflict.data["code"]) == (409, "type_change_pending")
    assert EventOrder.objects.filter(kind="type_change").count() == 1


@pytest.mark.django_db
def test_late_type_change_settlement_opens_refund_if_already_switched(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks)
    target = reverse("member-ticket-change-type", kwargs={"makerspace_id": event.makerspace_id, "pk": registration.pk})
    ticket = create_ticket(event, actor=staff, name="VIP", amount=Decimal(25))
    response = client_for(buyer).post(target, {"ticket_type_id": ticket.pk}, format="json")
    assert response.status_code == 200, response.data
    order = EventOrder.objects.get(pk=response.data["order"]["id"])
    payment = Payment.objects.get(subject_type="event_order", subject_id=order.pk)
    type(registration).objects.filter(pk=registration.pk).update(ticket_type=ticket)
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(payment, staff)
    order.refresh_from_db()
    assert order.status == "unfulfilled"
    assert RefundCase.objects.get(payment=payment).due_amount == payment.amount


@pytest.mark.django_db
def test_pass_replays_keyed_and_unkeyed_pending_purchases():
    space = l6_space()
    series = _series(space, make_staff(space))
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=Decimal(25))
    other = EventPassType.objects.create(makerspace=space, series=series, name="Premium", amount=Decimal(30))
    client = client_for(verified("fxj-pass-buyer"))
    target = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    key, body = str(uuid4()), {"pass_type_id": pass_type.pk}
    first = client.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert first.status_code == 201, first.data
    for response in (client.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key), client.post(target, body, format="json")):
        assert response.status_code == 201, response.data
        assert response.data["order"]["id"] == first.data["order"]["id"]
    conflict = client.post(target, {"pass_type_id": other.pk}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (conflict.status_code, conflict.data["code"]) == (409, "idempotency_conflict")
    assert EventOrder.objects.filter(kind="pass").count() == 1


@pytest.mark.django_db(transaction=True)
def test_quiz_retry_uses_one_attempt_and_rejects_changed_answers(world):
    space, _, staff, _, member = world
    quiz = create(staff, space, max_attempts=2)
    target = url("member-quiz-attempts", space, quiz["id"])
    body = {"answers": {"c1": {"option_id": "a"}, "y1": False}, "revision": quiz["revision"]}
    key = str(uuid4())
    first = member.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    replay = member.post(target, body, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert first.status_code == replay.status_code == 201
    assert first.data["id"] == replay.data["id"]
    refused = member.post(target, {**body, "answers": {"y1": True}}, format="json", HTTP_IDEMPOTENCY_KEY=key)
    assert (refused.status_code, refused.data["code"]) == (409, "idempotency_conflict")
    history = member.get(target)
    assert history.status_code == 200 and history.data["attempts_left"] == 1
    assert QuizAttempt.objects.count() == AuditLog.objects.filter(action="quiz.attempt_submitted").count() == 1


def test_answer_display_uses_frozen_option_and_grid_labels():
    schema = {"schema_version": 2, "form_id": "answer-test", "revision": 1, "questions": [
        {"id": "single", "type": "single_choice", "label": "Pick", "required": False,
         "options": [{"id": "option-x", "label": "Wood"}]},
        {"id": "multi", "type": "multi_choice", "label": "Pick more", "required": False,
         "options": [{"id": "option-y", "label": "Metal"}, {"id": "option-z", "label": "Other", "other": True}]},
        {"id": "grid", "type": "grid_single", "label": "Schedule", "required": False, "grid": {
            "rows": [{"id": "row-0", "label": "Monday"}], "columns": [{"id": "col-0", "label": "Morning"},
                {"id": "col-1", "label": "Evening"}]}},
    ]}
    snapshot = validate_submission(schema=schema, payload={"answers": {
        "single": {"option_id": "option-x"}, "multi": {"option_ids": ["option-y", "option-z"], "other_text": "Clay"},
        "grid": {"row-0": "col-1"},
    }})
    for row in (legacy := snapshot.snapshot)["answers"]:
        row.pop("display_labels", None)
    projected = project_answers(snapshot.schema, legacy, viewer="owner")
    labels = [["Wood"], ["Metal", "Other: Clay"], ["Monday: Evening"]]
    assert [answer["display_labels"] for answer in projected["answers"]] == labels
    assert [answer["display_labels"] for answer in snapshot.snapshot["answers"]] == labels
    historic = answers_for(SimpleNamespace(application_answers=json.dumps(legacy), application_schema=snapshot.schema))
    assert [answer["display_labels"] for answer in historic["answers"]] == labels
