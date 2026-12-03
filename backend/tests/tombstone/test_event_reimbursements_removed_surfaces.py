"""Travel-support routes and deadline work disappear while retention stays registered."""

from datetime import timedelta
from uuid import uuid4

import pytest
import yaml
from django.apps import apps as django_apps
from django.conf import settings
from django.urls import Resolver404, resolve
from django.utils import timezone
from rest_framework.test import APIClient

from apps.admin_api.serializers_makerspace_aux import MakerspaceSwitcherSerializer
from apps.event_reimbursements import object_capture, purge
from apps.event_reimbursements.models import ReimbursementProgramme
from apps.events.models import Event
from apps.makerspaces.module_purge_collectors_reimbursements import reimbursement_delete
from apps.makerspaces.platform import available_modules
from apps.operations.management.commands.run_scheduled_tasks import SCHEDULED_TASKS
from apps.separability.registry import pii_fields_for, purge_plan_for, registered_pii_models, runtime_active
from apps.separability.tombstones import unavailable_apps
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db

PII_FIELDS = {
    "event_reimbursements.GrantRequest": {
        "origin", "destination", "need_statement", "itinerary", "estimated_cost", "reason", "eligibility_snapshot",
    },
    "event_reimbursements.GrantAward": {"note"},
    "event_reimbursements.ReimbursementClaim": {"draft_payload", "extension_reason"},
    "event_reimbursements.ClaimLine": {"vendor", "description", "traveller", "source_note", "route"},
    "event_reimbursements.ClaimDecision": {"reason"},
    "event_reimbursements.ClaimLineDecision": {"reason"},
    "event_reimbursements.ClaimAppeal": {"statement"},
    "event_reimbursements.ClaimScreeningReview": {"note"},
    "event_reimbursements.ClaimAttendanceAttestation": {"note"},
}


def test_reimbursements_are_unavailable_even_when_installed_for_a_space():
    assert runtime_active("event_reimbursements") is False
    assert "event_reimbursements" in unavailable_apps()

    space = make_space("tombstoned-reimbursements")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events", "event_reimbursements"})
    space.save(update_fields=["enabled_modules"])
    space.refresh_from_db()

    assert {"events", "event_reimbursements"} <= set(space.enabled_modules)
    assert "event_reimbursements" not in available_modules(space)
    data = MakerspaceSwitcherSerializer(space).data
    assert "event_reimbursements" not in data["enabled_modules"]
    assert "event_reimbursements" in data["unavailable_apps"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/events/2/reimbursements/programme/",
        "/api/v1/admin/events/2/reimbursements/requests/",
        "/api/v1/admin/events/2/reimbursements/requests/3/decide/",
        "/api/v1/admin/events/2/reimbursements/crew-pool/",
        "/api/v1/admin/events/2/reimbursements/requests/3/direct-booking/",
        "/api/v1/admin/events/2/reimbursements/requests/3/direct-booking/cancel/",
        "/api/v1/admin/events/2/reimbursements/staff-claims/",
        "/api/v1/admin/events/2/reimbursements/claims/",
        "/api/v1/admin/events/2/reimbursements/claims/3/",
        "/api/v1/admin/events/2/reimbursements/claims/3/review/",
        "/api/v1/admin/events/2/reimbursements/claims/3/extend/",
        "/api/v1/admin/events/2/reimbursements/claims/3/attendance-attestations/",
        "/api/v1/admin/events/2/reimbursements/claims/3/receipt-allocation-overrides/",
        "/api/v1/admin/events/2/reimbursements/claims/3/correct-decision/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/request/submit/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/request/withdraw/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/award/accept/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/award/decline/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/claim/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/claim/submit/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/claim/appeal/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/receipt-files/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/receipt-files/3/",
        "/api/v1/member/makerspaces/1/events/2/reimbursement/receipt-files/3/complete/",
    ],
)
def test_no_reimbursement_route_resolves(path):
    with pytest.raises(Resolver404):
        resolve(path)


def test_neighbouring_event_badge_and_core_payout_routes_still_resolve():
    assert resolve("/api/v1/admin/events/2/badge-designs").url_name == "admin-event-badge-designs"
    assert resolve("/api/v1/member/event-payouts/").url_name == "member-event-payout-list"


def test_the_openapi_schema_does_not_advertise_reimbursements():
    response = APIClient().get("/schema/?format=json")

    assert response.status_code == 200
    paths = yaml.safe_load(response.content)["paths"]
    fragments = ("/reimbursements/", "/reimbursement/")
    assert [path for path in paths if any(fragment in path for fragment in fragments)] == []


def test_reimbursement_deadline_work_is_not_scheduled():
    task = "apps.event_reimbursements.tasks.sweep_deadlines_task"
    beat_tasks = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
    runner_tasks = {dotted for _name, dotted, _minutes in SCHEDULED_TASKS}

    assert task not in beat_tasks
    assert task not in runner_tasks


def test_reimbursement_programme_rows_are_still_readable():
    space = make_space("retained-reimbursements")
    approver = make_member("retained-reimbursements-approver", space)
    now = timezone.now()
    event = Event.objects.create(
        makerspace=space, title="Retained travel support", starts_at=now, ends_at=now + timedelta(hours=2),
    )
    programme = ReimbursementProgramme.objects.create(
        event=event,
        approved_by=approver,
        currency="INR",
        claim_due_at=now + timedelta(days=10),
        initialization_operation_id=uuid4(),
        initialization_digest="a" * 64,
    )

    retained = ReimbursementProgramme.objects.get(pk=programme.pk)
    assert retained.event_id == event.pk
    assert retained.currency == "INR"


def test_reimbursement_pii_purge_and_capture_stay_registered():
    labels = {label for label in registered_pii_models() if label.startswith("event_reimbursements.")}
    assert labels == PII_FIELDS.keys()
    assert {label: {field.field_name for field in pii_fields_for(label)} for label in labels} == PII_FIELDS

    plan = purge_plan_for("event_reimbursements")
    assert plan is not None
    assert set(plan.pii_labels) == labels
    assert plan.delete is reimbursement_delete

    provider = django_apps.get_app_config("event_reimbursements").retention_provider
    assert provider.key == "event_reimbursements"
    assert provider.preflight is purge.preflight
    assert provider.capture is object_capture.capture
