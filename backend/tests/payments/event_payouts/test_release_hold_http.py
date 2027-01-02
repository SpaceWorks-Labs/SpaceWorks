"""Browser hold and release, with refusal for a native session even after step-up.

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
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_rest_additional_support import PASSWORD, reauthenticate
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401
from tests.return_helpers import authenticated_client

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


def _assert_native_refusal(client, route, b, body):
    with no_domain_writes():
        response = _post(client, route, b, body, native=True)
    assert (response.status_code, response.json()) == (
        403, {"code": "full_session_required", "detail": "Full session required.", "fields": {}},
    )


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_hold_then_release_over_http_persists_once_audits_once_and_notifies_once(finance_bundle, settings, native):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    b = finance_bundle
    b.owner.email_verified_at = timezone.now()
    b.owner.save(update_fields=["email_verified_at"])
    if native:
        # A recent device step-up still cannot confer payout access.
        b.actor.set_password(PASSWORD)
        b.actor.save(update_fields=["password"])
        native_client = client_for(b.actor, b.space, True)
        reauthenticate(native_client, b.actor)
        client = authenticated_client(b.actor)
    else:
        client = client_for(b.actor, b.space, False)
    row = EventPayoutObligation.objects.get(pk=b.obligation.pk)

    hold = {"operation_id": str(uuid4()), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
            "kind": "eligibility", "reason_code": "finance_review", "note": "Venue proof is missing.", "hold_until": (timezone.now() + timedelta(days=30)).isoformat(),
            "evidence_refs": []}
    if native:
        _assert_native_refusal(native_client, "finance-event-payout-hold", b, hold)
    held = _post(client, "finance-event-payout-hold", b, hold)
    assert held.status_code == 200, held.data
    marker = PayoutHold.objects.get(obligation=row, action="hold")
    assert held.data == {"id": str(row.pk), "version": row.version + 1, "state": row.state, "hold_id": str(marker.pk)}
    row.refresh_from_db()
    assert (row.eligibility_status, row.hold_reason_code, row.version) == ("held", "finance_review", held.data["version"])
    assert (_audits(b, "finance.event_payout.held"), _count(b, "event_payout.held")) == (1, 1)
    detail = client.get(reverse("finance-event-payout-detail", kwargs={"makerspace_id": b.space.pk, "obligation_id": row.pk}),
                        HTTP_ORIGIN=ORIGIN)
    # The encrypted note is read back in plain text, so whoever releases the hold sees why it was placed.
    assert [(item["reason_code"], item["note"]) for item in detail.data["holds"]] == [("finance_review", "Venue proof is missing.")]

    release = {"operation_id": str(uuid4()), "expected_version": row.version, "eligibility_revision": row.eligibility_revision,
               "kind": "eligibility", "reason_code": "finance_cleared", "hold_id": str(marker.pk), "evidence_refs": []}
    if native:
        _assert_native_refusal(native_client, "finance-event-payout-release-hold", b, release)
    released = _post(client, "finance-event-payout-release-hold", b, release)
    assert released.status_code == 200, released.data
    release_marker = PayoutHold.objects.get(obligation=row, action="release")
    assert release_marker.releases_id == marker.pk and release_marker.kind == "eligibility"
    assert released.data == {"id": str(row.pk), "version": row.version + 1, "state": row.state,
                             "hold_id": str(release_marker.pk)}
    row.refresh_from_db()
    assert (row.eligibility_status, row.hold_reason_code, row.version) == ("needs_acknowledgement", "", released.data["version"])
    assert (_audits(b, "finance.event_payout.hold_released"), _count(b, "event_payout.hold_released")) == (1, 1)

    # A replay of the same release is answered from the receipt and changes nothing: no second marker, audit or notice.
    again = _post(client, "finance-event-payout-release-hold", b, release)
    assert again.status_code == 200 and again.data == released.data
    assert PayoutHold.objects.filter(obligation=row, action="release").count() == 1
    assert (_audits(b, "finance.event_payout.hold_released"), _count(b, "event_payout.hold_released")) == (1, 1)
    assert (_audits(b, "finance.event_payout.held"), _count(b, "event_payout.held")) == (1, 1)
