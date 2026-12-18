"""Round 16 shard 15 (decisions 760, 898): event registrations read against the clock (badge receipts, consent repair).

Rows are real persisted rows of a fresh tenant; the clock is frozen at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end):

* ``badge_prints.record_receipts``  a receipt with no ``printed_at`` is stamped with the instant of the call
* ``collaborative_consent.consent_repair_event_ids``  an active registration needs a consent repair only while its PUBLISHED event is still running (``now < ends_at``, strict)
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4, uuid5

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _registration(tenant, end, member):
    from apps.events.models import EventRegistration
    event = make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR)(tenant, end)
    row = fill(EventRegistration, tenant.ctx, event=event, member=member, status="registered", name="Census guest",
               email=uuid4().hex[:8] + "@example.test")
    return event, row


def receipts(invoke, case, patch):
    from apps.events.models import EventBadgePrint
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    event, registration = _registration(tenant, end, tenant.member)
    for at in (end - EDGE, end, end + EDGE):
        operation = uuid4()
        freeze(patch, at)
        assert invoke(event, [{"operation_id": operation, "registration_id": registration.pk}], source_revalidate=lambda fresh: None) == (1, 0), (case.name, at)
        assert EventBadgePrint.objects.get(event=event, operation_id=operation).printed_at == at, (case.name, at)


def consent_repair(invoke, case, patch):
    from apps.makerspaces.models import MakerspaceWaiver
    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    event, registration = _registration(tenant, end, tenant.member)
    waiver = fill(MakerspaceWaiver, tenant.ctx, makerspace=tenant.space, is_active=True)  # an active host waiver the member has not accepted
    for at, owed in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        assert invoke([event], tenant.member, {tenant.space.pk: waiver}, {event.pk: registration}) == (
            {event.pk} if owed else set()
        ), (case.name, at)


def bulk_receipt(invoke, case, patch):
    from apps.events.models import EventBadgePrint, EventIdCard

    end = case.bounds[1]
    tenant = tenants(mk_world(case))[0]
    event, registration = _registration(tenant, end + HOUR, tenant.member)
    card = EventIdCard.objects.create(event=event, registration=registration, makerspace=tenant.space,
                                      person=tenant.member, valid_until=end + HOUR)
    for index, at in enumerate((end - EDGE, end, end + EDGE)):
        namespace = uuid4()
        job = SimpleNamespace(pk=index + 1, params={"print_receipt_namespace": str(namespace),
                                                   "rendered_cards": [{"id": card.pk, "role": "attendee"}]})
        freeze(patch, at)
        invoke(event, tenant.actor, job=job)
        freeze(patch, at + EDGE)
        invoke(event, tenant.actor, job=job)
        receipt = EventBadgePrint.objects.get(event=event, operation_id=uuid5(namespace, str(card.pk)))
        assert (receipt.printed_at, receipt.card_id, receipt.method, receipt.role) == (at, card.pk, "bulk", "attendee")


_RECEIPTS, _CONSENT = key("events.badge_prints", "record_receipts"), key("events.collaborative_consent", "consent_repair_event_ids")
_BULK = key("events.badge_prints", "record_bulk")
CASES = {_RECEIPTS: callable_case(_RECEIPTS, receipts), _CONSENT: callable_case(_CONSENT, consent_repair),
         _BULK: callable_case(_BULK, bulk_receipt)}
DATABASE_CASES = set(CASES)
