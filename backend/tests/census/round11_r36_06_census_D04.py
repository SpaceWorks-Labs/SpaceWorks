"""Round 36, shard 06 (decisions 627, 760, 1016): the machine session preview's closing time and the payment-reminder notice's liveness.

* ``machines.views_sessions_member.MemberSessionPreviewView.get``  ``closes_at`` is the end of the space's CURRENT opening interval (local wall clock, New York, DST-safe) and ``null`` when the space is closed
  right now: ``null`` at ``open - 1us``, the close instant from ``open`` to ``close - 1us``, ``null`` again at ``close``. The world is ``tests/machines/session_helpers.session_world`` (a member of a space with
  ``machines.sessions`` on and a priced machine) with one local ``09:00-17:00`` exception on the scenario day, routed through ``member-machine-session-preview`` like the module's own suite (autocommit: an HTTP read)
* ``payments.notifications_p2.eligible``  a payment-reminder envelope (``payment_due_today``, built by the real ``notify_payment`` for a real ``payments.due`` ``ReminderSchedule``) is deliverable only while
  ``reminders._current_payment`` still selects its step at ``timezone.now()``: not before the due local midnight, live through that local day, dead from the next local midnight (a due-day notice never says
  "due today" on a later day). The world is ``mk_world`` + the charge ``round11_r33c_11`` raises (``create_payment`` with ``due_at`` the local midnight)
"""
from datetime import datetime, time
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r33c_09_census_D04 import subject_request
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")


def preview(invoke, case, patch):
    from django.urls import reverse
    from apps.makerspaces.models import Makerspace
    from tests.machines.session_helpers import session_world
    from tests.return_helpers import authenticated_client
    w = session_world("r36-prev-" + uuid4().hex[:8])
    local = lambda hour: datetime.combine(case.date, time(hour), tzinfo=NY)  # noqa: E731
    opens, closes = local(9), local(17)
    Makerspace.objects.filter(pk=w.space.pk).update(timezone="America/New_York", opening_hours={
        "weekly": {}, "exceptions": {case.date.isoformat(): [{"start": "09:00", "end": "17:00"}]}})
    client = authenticated_client(w.member)
    url = reverse("member-machine-session-preview", kwargs={"machine_id": w.machines[0].pk})
    for at, closing in ((opens - EDGE, None), (opens, closes), (closes - EDGE, closes), (closes, None), (closes + EDGE, None)):
        freeze(patch, at)
        response = client.get(url)
        assert response.status_code == 200, (case.name, at, response.status_code, getattr(response, "data", None))
        got = response.json()["closes_at"]
        assert (datetime.fromisoformat(got) if got else None) == closing, (case.name, at, got, closing)


def payment_notice(invoke, case, patch):
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.operations.models_reminders import ReminderSchedule
    from apps.payments import reminders
    from apps.payments.notifications import notify_payment
    from apps.payments.services import create_payment
    patch.setattr(reminders, "_eligible", lambda space: True)  # the billing.reminders switch is not under test
    patch.setattr("apps.integrations.notification_outbox.enqueue", lambda pk: None)
    world = mk_world(case)
    from apps.payments.models import MakerspaceBillingSettings
    # A later step, so that the due-day notice is not the last one (the last step never expires, decision 2398).
    MakerspaceBillingSettings.objects.update_or_create(makerspace=world.space, defaults={"reminder_days_before": [1], "reminder_days_after": [3], "max_reminders": 5})
    start, end = case.bounds  # the due local midnight D and the next one
    freeze(patch, start)
    request = subject_request(world)
    payment = create_payment(makerspace=world.space, subject_type="membership_request", subject_id=request.pk, member=request.user,
                             amount=Decimal("10"), currency="usd", created_by=world.actor, due_at=start)
    due, offsets = reminders._steps(world.space, payment)
    assert due == start and 0 in offsets, (case.name, due, offsets)
    reminder = ReminderSchedule.objects.create(makerspace=world.space, source="payments.due", subject=str(payment.pk), kind="day:0", offset_seconds=0,
                                               due_at=due, remind_at=due)
    notify_payment(payment, "payment_due_today", requester_only=True, reminder=reminder)
    envelope = NotificationEnvelope.objects.get(makerspace=world.space, source_id=payment.pk, event="payment_due_today", recipient=payment.member)
    for at, live in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        assert invoke(envelope) is live, (case.name, at, live)


_K = (("machines.views_sessions_member", "MemberSessionPreviewView.get", preview), ("payments.notifications_p2", "eligible", payment_notice))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset({key("machines.views_sessions_member", "MemberSessionPreviewView.get")})  # an HTTP read: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
