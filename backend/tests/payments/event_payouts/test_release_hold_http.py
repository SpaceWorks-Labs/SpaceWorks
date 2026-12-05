"""Holding then releasing a payout through the real HTTP routes, browser and native.

Regression: release-hold locked the active hold with ``select_for_update()`` over a query that
filters on the reverse one-to-one ``released_by_entry`` (a LEFT OUTER JOIN), which Postgres
rejects with "FOR UPDATE cannot be applied to the nullable side of an outer join".
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.event_payouts.eligibility_models import PayoutHold
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_additional_support import PASSWORD, reauthenticate
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]
ORIGIN = "http://localhost:5000"


def _post(client, route, b, body, native=False):
    path = reverse(route, kwargs={"makerspace_id": b.space.pk, "obligation_id": b.obligation.pk})
    # A native client carries a makerspace selection and no browser Origin; sending both is refused by origin scoping.
    extra = {} if native else {"HTTP_ORIGIN": ORIGIN}
    return client.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=str(body["operation_id"]), **extra)


def _count(b, event):
    return NotificationEnvelope.objects.filter(makerspace=b.space, source_kind="finance.event_payout",
                                               source_id=str(b.obligation.pk), event=event).count()


def _audits(b, action):
    return AuditLog.objects.filter(makerspace=b.space, action=action).count()


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_hold_then_release_over_http_persists_once_audits_once_and_notifies_once(finance_bundle, settings, native):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b = finance_bundle
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    if native:
        # A device session has no browser step-up: hold/release require a recent one, so take it as a client does.
        b.actor.set_password(PASSWORD)
        b.actor.save(update_fields=["password"])
    client = client_for(b.actor, b.space, native)
    if native:
        reauthenticate(client, b.actor)
    row = EventPayoutObligation.objects.get(pk=b.obligation.pk)

    hold = {"operation_id": str(uuid4()), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
            "kind": "eligibility", "reason_code": "finance_review", "hold_until": (timezone.now() + timedelta(days=30)).isoformat(),
            "evidence_refs": []}
    held = _post(client, "finance-event-payout-hold", b, hold, native)
    assert held.status_code == 200, held.data
    marker = PayoutHold.objects.get(obligation=row, action="hold")
    assert held.data == {"id": str(row.pk), "version": row.version + 1, "state": row.state, "hold_id": str(marker.pk)}
    row.refresh_from_db()
    assert (row.eligibility_status, row.hold_reason_code, row.version) == ("held", "finance_review", held.data["version"])
    assert (_audits(b, "finance.event_payout.held"), _count(b, "event_payout.held")) == (1, 1)

    release = {"operation_id": str(uuid4()), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
               "kind": "eligibility", "reason_code": "finance_cleared", "hold_id": str(marker.pk), "evidence_refs": []}
    released = _post(client, "finance-event-payout-release-hold", b, release, native)
    assert released.status_code == 200, released.data
    release_marker = PayoutHold.objects.get(obligation=row, action="release")
    assert release_marker.releases_id == marker.pk and release_marker.kind == "eligibility"
    assert released.data == {"id": str(row.pk), "version": row.version + 1, "state": row.state,
                             "hold_id": str(release_marker.pk)}
    row.refresh_from_db()
    assert (row.eligibility_status, row.hold_reason_code, row.version) == ("needs_acknowledgement", "", released.data["version"])
    assert (_audits(b, "finance.event_payout.hold_released"), _count(b, "event_payout.hold_released")) == (1, 1)

    # A replay of the same release is answered from the receipt and changes nothing: no second marker, audit or notice.
    again = _post(client, "finance-event-payout-release-hold", b, release, native)
    assert again.status_code == 200 and again.data == released.data
    assert PayoutHold.objects.filter(obligation=row, action="release").count() == 1
    assert (_audits(b, "finance.event_payout.hold_released"), _count(b, "event_payout.hold_released")) == (1, 1)
    assert (_audits(b, "finance.event_payout.held"), _count(b, "event_payout.held")) == (1, 1)
