import json
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts import rbac
from apps.events import event_authority
from apps.events.contributions import ports
from apps.events.contributions.models_roles import EventRoleAssignment, EventRolePosting
from apps.events.contributions.runtime import ContributorPorts
from apps.events.contributions.subjects import subject_for
from apps.events.programme.answer_projection import organizer_answers
from tests.events.collab_helpers import client_for
from tests.events.staff_grant_helpers import grant_fixture
from tests.events.ticketing_helpers import account

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]

SNAPSHOT = {"answers": [{"id": "q1", "type": "text", "value": "x"}]}


@pytest.fixture
def role_detail(settings):
    settings.PII_ENCRYPTION_ENABLED = False
    space, manager, registrar, event, _ = grant_fixture("manage_registrations", slug="empty-role-form")
    space.enabled_features += ["events.volunteering"]
    space.save(update_fields=["enabled_features"])
    posting = EventRolePosting.objects.create(
        event=event, makerspace=space, role="volunteer", title="Welcome crew", state="open",
        opens_at=timezone.now() - timedelta(days=1), closes_at=event.starts_at,
    )
    assignment = EventRoleAssignment.objects.create(
        event=event, makerspace=space, posting=posting, member=account("empty-role-form-applicant"),
        role="volunteer", state="applied", answers=json.dumps(SNAPSHOT),
    )
    return assignment, manager, registrar


def test_role_detail_returns_empty_answers_when_posting_has_no_form(role_detail, monkeypatch):
    monkeypatch.setattr(ports, "_adapter", ContributorPorts())
    assignment, manager, _ = role_detail
    assignment.posting.refresh_from_db()
    assert assignment.posting.form_schema == {}

    url = reverse("events-programme-admin-roles", args=[assignment.event_id, assignment.pk])
    response = client_for(manager).get(url)

    assert response.status_code == 200, response.content
    assert response.data["answers"] == []


@pytest.mark.parametrize("schema", [{}, [], None])
def test_organizer_answers_omits_snapshot_answers_when_schema_is_empty(role_detail, schema):
    assignment, manager, _ = role_detail

    projected = organizer_answers(
        event=assignment.event, actor=manager, subject=subject_for(assignment), schema=schema, snapshot=SNAPSHOT,
    )

    assert projected["answers"] == []


def test_organizer_answers_rejects_nonempty_invalid_schema(role_detail):
    assignment, manager, _ = role_detail

    with pytest.raises(ValidationError) as error:
        organizer_answers(
            event=assignment.event, actor=manager, subject=subject_for(assignment),
            schema={"questions": []}, snapshot=SNAPSHOT,
        )

    assert error.value.code == "invalid_form_schema"
    assert error.value.messages == ["Use schema_version 2."]


def test_organizer_answers_requires_view_audit_even_when_schema_is_empty(role_detail):
    assignment, _, registrar = role_detail
    assert event_authority.can(registrar, assignment.event, "manage_registrations")
    assert not rbac.can(registrar, rbac.Action.VIEW_AUDIT, assignment.makerspace_id)

    with pytest.raises(PermissionDenied) as error:
        organizer_answers(
            event=assignment.event, actor=registrar, subject=subject_for(assignment), schema={}, snapshot=SNAPSHOT,
        )

    assert error.value.status_code == 403
    assert error.value.get_codes() == "permission_denied"
