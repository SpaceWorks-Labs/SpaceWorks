"""Event natural-key and operation-key replay contracts through their real APIs."""
import base64
from uuid import uuid4

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.credentials.models import EventCredentialCommand, EventRegistrationCredential
from apps.events.models import EventBadgePrint, EventShortLink
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
CASES = {
    "apps.events.views_badge_prints.EventBadgeReceiptsView:POST": "badge",
    "apps.events.views_short_links_admin.EventShortLinkView:POST": "short_link",
    "apps.events.credentials.views.CredentialRotateView:POST": "rotate",
    "apps.events.credentials.views.CredentialRevokeView:POST": "revoke",
}


@pytest.fixture
def event_world():
    from tests.events.checkin_helpers import make_event, make_member, make_staff, register
    from tests.events.ticketing_helpers import event_space
    from tests.parity_0120.e_b2.helpers import issue_cards, live_event, publish_badge, register as badge_register
    from apps.events.credentials.boundary import event_command
    from apps.events.credentials.workflow import issue_locked, prepare_issue

    overrides = dict(EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION=1,
                     EVENT_REGISTRATION_CREDENTIAL_KEYS={"1": base64.b64encode(b"e" * 32).decode()},
                     EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY=base64.b64encode(b"d" * 32).decode())
    with override_settings(**overrides), seed_context(transactional=True):
        space, badge_event, operator = live_event("census-d02-badges")
        publish_badge(space, badge_event, operator)
        _, badge_registration = badge_register(space, badge_event, "d02-holder")
        issue_cards(badge_event)
        link_space = event_space("census-d02-links")
        link_space.enabled_features += ["events.short_links"]
        link_space.save(update_fields=["enabled_features"])
        link_event, link_staff = make_event(link_space), make_staff(link_space)
        credential_space = event_space("census-d02-credentials")
        credential_event, credential_staff = make_event(credential_space), make_staff(credential_space)
        holder = make_member(credential_space)
        registration = register(credential_event, holder)
        from tests.events.admitted_setup_r41_cx11a import admitted
        with admitted(credential_event, credential_staff, command="credentials.workflow.command", permission="check_in"):
            prepared = prepare_issue(credential_event.pk, registration.pk)
        with event_command(credential_event.pk, actor=credential_staff, permission="check_in",
                           account_ids=(holder.pk,)) as (locked, actor):
            registration.event = locked
            issue_locked(locked, registration, actor=actor, prepared=prepared)
        yield {"badge": (badge_event, operator, badge_registration), "link": (link_event, link_staff),
               "credential": (credential_event, credential_staff, registration)}


def test_badge_receipt_retry_returns_duplicate_and_changes_no_rows(event_world):
    event, actor, registration = event_world["badge"]
    url = f"/api/v1/admin/events/{event.pk}/badges/print-receipts"
    body = {"receipts": [{"operation_id": str(uuid4()), "registration_id": registration.pk,
                          "stock": "a6-portrait", "role": "attendee", "printed_at": timezone.now().isoformat()}]}
    request = prepare_replay(world_for(event.makerspace, actor, registration=registration), url, values=body)
    audits = AuditLog.objects.filter(action="event_badge.printed").count()
    first = request.send()
    assert (first.status_code, first.data) == (200, {"recorded": 1, "duplicates": 0})
    assert EventBadgePrint.objects.filter(event=event).count() == 1
    assert AuditLog.objects.filter(action="event_badge.printed").count() == audits + 1
    before = request.effects()
    second = request.send()
    assert (second.status_code, second.data) == (200, {"recorded": 0, "duplicates": 1})
    unchanged(before)


@pytest.mark.parametrize("changed_field", ["stock"])
def test_badge_receipt_same_key_with_changed_stock_is_refused(event_world, changed_field):
    event, actor, registration = event_world["badge"]
    key = str(uuid4())
    url = f"/api/v1/admin/events/{event.pk}/badges/print-receipts"
    item = {"operation_id": key, "registration_id": registration.pk, "stock": "a6-portrait",
            "role": "attendee", "printed_at": timezone.now().isoformat()}
    request = prepare_replay(world_for(event.makerspace, actor, registration=registration), url,
                             values={"receipts": [item]})
    different = request.changed({("receipts", 0, changed_field): "a5-landscape"})
    first = request.send()
    assert (first.status_code, first.data) == (200, {"recorded": 1, "duplicates": 0})
    before = request.effects()
    conflict = different.send()
    with replay_assertion():
        assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_conflict")
        unchanged(before)


def test_short_link_replay_returns_existing_code_and_exactly_one_audit(event_world):
    event, actor = event_world["link"]
    browser, url = authenticated_client(actor), f"/api/v1/admin/events/{event.pk}/short-link/"
    audits = AuditLog.objects.filter(action="event.short_link.created").count()
    first = browser.post(url)
    assert first.status_code == 201, first.data
    assert EventShortLink.objects.filter(event=event).count() == 1
    assert AuditLog.objects.filter(action="event.short_link.created").count() == audits + 1
    before = effects()
    second = browser.post(url)
    assert second.status_code == 200, second.data
    assert second.data == first.data
    unchanged(before)


@pytest.mark.parametrize("action", ["rotate", "revoke"])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_credential_replay_and_changed_version_have_exact_results(event_world, action, transport):
    event, actor, registration = event_world["credential"]
    url = reverse("events-programme-admin-registrations-credential-" + action,
                  kwargs={"pk": event.pk, "registration_id": registration.pk})
    request = prepare_replay(world_for(event.makerspace, actor, event=event, registration=registration),
                             url, transport=transport, values={"expected_version": event.version})
    different = request.changed({"expected_version": event.version + 1})
    audits = AuditLog.objects.count()
    receipts = EventCredentialCommand.objects.count()
    first = request.send()
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    assert first.data["state"] == "applied"
    assert first.data["credential_generation"] == (2 if action == "rotate" else None)
    assert EventCredentialCommand.objects.count() == receipts + 1
    assert EventRegistrationCredential.objects.filter(registration=registration).count() == (2 if action == "rotate" else 1)
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == (
        ["event.credential_revoked", "event.credential_issued"] if action == "rotate" else ["event.credential_revoked"])
    before = request.effects()
    replay = request.send()
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before)
    refused = different.send()
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    unchanged(before)
