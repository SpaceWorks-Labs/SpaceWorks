"""Platform writes keep one announcement or invoice and its committed effects."""
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.services_device_tokens import issue_device_token_pair
from apps.audit.models import AuditLog
from apps.integrations.models import EmailLog
from apps.managed_hosting.billing_notices import ACTION, SOURCE
from apps.managed_hosting.models import HostingInvoice
from apps.space_controls.models import PlatformAnnouncement
from rest_framework.exceptions import AuthenticationFailed
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.managed_hosting.test_billing_notifications import billing_world  # noqa: F401
from tests.r2_superadmin_local.helpers import space, superadmin
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_platform, pytest.mark.area_audit]
CASES = (
    "apps.managed_hosting.views_platform.InvoiceListCreateView:POST",
    "apps.space_controls.views_announcements.AnnouncementListCreateView:POST",
)


def platform_session(actor, tenant):
    # Platform accounts can use a browser session. Native token issuance requires a person.
    with pytest.raises(AuthenticationFailed) as refused:
        issue_device_token_pair(actor, None)
    assert (refused.value.status_code, refused.value.get_codes()) == (401, "authentication_failed")
    return SimpleNamespace(actor=actor, space=tenant, objects={"makerspace": tenant},
                           clients={"browser": bearer_client(actor, recent=True)})


def test_platform_announcement_replays_one_start_and_refuses_changed_body():
    tenant = space("d02-announcement-space")
    actor = superadmin("d02-announcement-operator")
    world = platform_session(actor, tenant)
    announce = request(world, reverse("admin-platform-announcements"), values={
        "title": "D02 maintenance", "body": "A scheduled workshop closure", "starts_at": None,
        "audience": "selected_spaces", "makerspace_ids": [tenant.pk], "send_email": True,
    })
    changed = announce.changed({"body": "A different closure"})
    assert changed.headers == announce.headers and announce.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = PlatformAnnouncement.objects.filter(created_by=actor)
    audits = AuditLog.objects.filter(actor=actor, action="space_control.announcement_created")
    assert rows.count() == audits.count() == 0

    first = announce.send()
    assert answer(first) == (201, None), first.data
    row = rows.get()
    assert (first.data["id"], parse_datetime(first.data["starts_at"]), first.data["makerspaces"]) == (
        row.pk, row.starts_at, [{"id": tenant.pk, "name": tenant.name}])
    assert row.body == "A scheduled workshop closure" and row.send_email and row.email_sent_at is None
    assert len(row.submission_key) == len(row.submission_payload) == 64
    audit = audits.get()
    assert (audit.target_id, audit.meta["space_count"], audit.meta["send_email"]) == (str(row.pk), 1, True)
    assert list(row.targets.values_list("makerspace_id", flat=True)) == [tenant.pk]

    before = announce.effects()
    replay = announce.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert rows.count() == audits.count() == row.targets.count() == 1
    unchanged(before)


def test_platform_invoice_replays_the_first_number_and_issued_notice(billing_world):
    tenant, actor = billing_world.space, billing_world.operator
    world = platform_session(actor, tenant)
    invoice = request(world, reverse("admin-platform-hosting-invoices"), values={
        "makerspace_id": tenant.pk, "description": "D02 replay invoice", "amount_minor": 5000,
        "currency": "USD", "due_on": str(timezone.localdate()),
    })
    changed = invoice.changed({"amount_minor": 5500})
    assert changed.headers == invoice.headers and invoice.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = HostingInvoice.objects.filter(makerspace=tenant).exclude(pk=billing_world.invoice.pk)
    assert rows.count() == 0

    first = invoice.send()
    assert answer(first) == (201, None), first.data
    row = rows.get()
    assert (first.data["id"], first.data["number"], row.amount_minor, row.currency, row.status) == (
        row.pk, row.number, 5000, "USD", "open")
    audits = AuditLog.objects.filter(makerspace=tenant, target_id=str(row.pk), action="managed_hosting.invoice_created")
    issued = AuditLog.objects.filter(action=ACTION, target_id=str(row.pk), meta__kind="issued")
    audit = audits.get()
    assert audit.actor_id == actor.pk and len(audit.meta["operation"]) == len(audit.meta["fingerprint"]) == 64
    logs = EmailLog.objects.filter(source_kind=SOURCE, source_id=issued.get().pk, event="hosting_invoice_issued")
    assert set(logs.values_list("recipient_id", flat=True)) == {billing_world.manager.pk, actor.pk}
    assert logs.count() == 2

    before = invoice.effects()
    replay = invoice.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    unchanged(before)
    conflict = changed.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert rows.count() == audits.count() == issued.count() == 1 and logs.count() == 2
    unchanged(before)
