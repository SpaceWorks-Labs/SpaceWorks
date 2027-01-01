"""Round 8 (CENSUS-CLOSE, decision 627): the nine product sites that used the implicit UTC zone for a
tenant's local day or notice, as executable proofs under the five New York boundary scenarios.

``case.now`` is 23:30 on the scenario's local day and ``case.bounds`` are that day's UTC midnights, so
probing ``start``, ``end - EDGE`` and ``end`` puts the clock on both sides of the LOCAL midnight; the UTC
day differs from the local one at ``end - EDGE`` in every scenario. Expected values are literals built
from stdlib zoneinfo wall-clock datetimes, never from the product's own helper.
"""
from contextlib import nullcontext
from datetime import datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from django.utils import formats, timezone

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r40a_00_census_D04 import no_db
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def local(day, *clock):
    return datetime.combine(day, time(*clock), tzinfo=NY)


def space_for(case, **extra):
    return NS(**vars(case.space()), **extra)


def card_check_day(case, patch):
    from apps.card_designs.models import CardVerifyCheckDay

    world, (start, end) = seed_world(case.now), case.bounds
    for at in (start, end - EDGE, end):
        freeze(patch, at)
        yield Probe({"makerspace_id": world.space.pk, "makerspace": world.space}, None)
    freeze(patch, end - EDGE)  # the lookup path used when the caller holds only the id
    yield Probe({"makerspace_id": world.space.pk}, None)
    rows = dict(CardVerifyCheckDay.objects.filter(makerspace=world.space).values_list("day", "count"))
    assert rows == {case.date: 3, case.date + DAY: 1}


def loan_notice_window(case, patch):
    start, end = case.bounds
    event = {"title": "Census event", "starts_at": start, "ends_at": end, "timezone_name": "America/Los_Angeles"}
    there = [at.astimezone(ZoneInfo("America/Los_Angeles")) for at in (start, end)]
    window = " to ".join(f"{formats.date_format(at, 'DATETIME_FORMAT')} {at:%Z}" for at in there)
    yield Probe({"rendered": {"subject": "Loan issued", "text": "Body"}, "event": event, "makerspace": case.space()},
                {"subject": "Loan issued (for Census event)",
                 "text": f"Body\n\nFor event: Census event\nEvent window: {window}"})


def fablab_interval(case, patch):
    start, end = case.bounds
    expected = " to ".join(f"{formats.date_format(local(day, 0), 'DATETIME_FORMAT')} {local(day, 0):%Z}"
                           for day in (case.date, case.date + DAY))
    yield Probe({"starts_at": start, "ends_at": end, "zone": "America/New_York"}, expected)


def trial_reminder(case, patch):
    """Persisted world: remind re-reads its row under a lock (D03 race fix), so it needs a stored trial row."""
    from apps.managed_hosting import trials
    from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment

    start, end = case.bounds
    world = seed_world(case.now)
    plan = HostingPlan.objects.create(key="census-" + world.space.slug[:30], name="Census plan")
    assignment = SpacePlanAssignment.objects.create(makerspace=world.space, plan=plan, trial_ends_at=end)
    sent = []
    patch.setattr(trials, "schedule_manager_mail", lambda space_id, *, subject, body, event: sent.append(body()))
    for ends_at, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        sent.clear()
        SpacePlanAssignment.objects.filter(pk=assignment.pk).update(trial_ends_at=ends_at, reminders_sent=[])
        row = SpacePlanAssignment.objects.select_related("makerspace", "plan").get(pk=assignment.pk)
        yield Probe({"row": row, "now": ends_at - timedelta(hours=12)}, True)
        assert len(sent) == 1 and f"trial for {world.space.name} ends on {day.isoformat()}." in sent[0], (day, sent)
        assert SpacePlanAssignment.objects.get(pk=assignment.pk).reminders_sent == ["trial:7", "trial:1"]


def pay_link_mail(case, patch):
    from apps.operations import notifications_p2
    from apps.payments import pay_links

    sent = []
    patch.setattr(pay_links, "link_url", lambda token: "https://example.test/pay/" + token)
    patch.setattr(notifications_p2, "direct_mail_unless_routed", lambda **kwargs: sent.append(kwargs["text"]))
    start, end = case.bounds
    payment = NS(makerspace=space_for(case, name="Census space"), currency="usd", amount="5.00",
                 subject_label="Fee", get_subject_type_display=lambda: "Fee")
    for expires_at, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        sent.clear()
        yield Probe({"payment": payment, "token": "tok", "email": "a@example.test",
                     "link": NS(expires_at=expires_at, pk=9)}, None)
        there = expires_at.astimezone(ZoneInfo(payment.makerspace.timezone))
        assert there.date() == day
        assert sent and f"This link expires on {formats.date_format(there, 'DATETIME_FORMAT')} {there:%Z}." in sent[0], (day, sent)


def area_reminder_day(case, patch):
    from apps.audit import services as audit
    from apps.payments import area_reminder, checkout_subject, notifications, outstanding, reconciliation
    from apps.payments.models import Payment

    payment = NS(status=Payment.Status.PENDING, member=NS(email="a@example.test"), makerspace=case.space())
    # 58d619f8c: the space is locked and the row re-read under that lock before anything is sent.
    rows = NS(first=lambda: payment, select_for_update=lambda **kwargs: NS(select_related=lambda *names: rows))
    patch.setattr(area_reminder, "Payment", NS(objects=NS(filter=lambda **kwargs: rows), Status=Payment.Status))
    patch.setattr(area_reminder, "lock_makerspaces", lambda ids, **kwargs: None)
    patch.setattr(checkout_subject, "unplaced_reasons", lambda payments: {})  # 699898721
    no_db(patch)  # send_reminder is one transaction; this proof is about its clock
    asked = []
    patch.setattr(outstanding, "uncollectable_ids", lambda charges: asked.append(charges) or set())  # nobody is refused
    patch.setattr(reconciliation, "_require_record_authority", lambda actor, payments: None)
    patch.setattr(audit, "record", lambda *args, **kwargs: None)
    occurrences = []
    patch.setattr(notifications, "notify_payment", lambda row, event, **kwargs: occurrences.append(kwargs["occurrence"]))
    start, end = case.bounds
    for at, day in ((start, case.date), (end - EDGE, case.date), (end, case.date + DAY)):
        occurrences.clear()
        freeze(patch, at)
        yield Probe({"actor": None, "makerspace_id": 123, "payment_id": 1}, payment)
        assert occurrences == [day.isoformat()], (at, occurrences)
    assert asked and all(charges is rows for charges in asked), "the closed-charge question is asked about this charge"


def donation_export_name(case, patch):
    from apps.admin_api import exports
    from apps.payments.donations import views_staff_area as module

    names = []
    space = space_for(case, slug="census")
    patch.setattr(module, "staff_space", lambda user, makerspace_id, feature: space)
    patch.setattr(module, "require_pii_access", lambda user, makerspace_id: None)
    class Rows:
        def select_related(self, *args):
            return self

        def filter(self, **kwargs):
            return self

        def __getitem__(self, item):
            return []

    patch.setattr(module, "scoped", lambda user, model, makerspace_id: Rows())
    patch.setattr(module, "payments_by_gift", lambda gifts, makerspace_id: {})
    patch.setattr(module, "tenant_write", lambda makerspace_id, **_more: nullcontext())
    patch.setattr(module.audit, "record", lambda *args, **kwargs: None)
    patch.setattr(exports, "csv_response", lambda table, name: names.append(name) or name)
    start, end = case.bounds
    request = NS(user=None, query_params={})
    for at, day in ((start, case.date), (end - EDGE, case.date), (end, case.date + DAY)):
        freeze(patch, at)
        yield Probe({"self": module.DonationExportView(), "request": request, "makerspace_id": 123},
                    f"donations-census-{day.isoformat()}.csv")


def printer_month_hours(case, patch):
    from apps.machines import public_printer_stats as module

    start, end = case.bounds
    seen = {}
    requests = NS(filter=lambda **kwargs: seen.update(requests=kwargs["completed_at__gte"])
                  or NS(aggregate=lambda **kwargs: {"total": 60}))
    manual = NS(filter=lambda **kwargs: seen.update(manual=kwargs["created_at__gte"])
                or NS(aggregate=lambda **kwargs: {"total": 1}))
    for at in (start, end - EDGE, end):
        local_day = at.astimezone(NY).date()
        first = datetime(local_day.year, local_day.month, 1, tzinfo=NY)  # local midnight of the 1st
        seen.clear()
        freeze(patch, at)
        yield Probe({"requests": requests, "manual": manual, "makerspace": case.space()}, 2.0)
        assert seen == {"requests": first, "manual": first}, (at, seen)
    assert module.COMPLETED  # the status filter stays in the product


def embed_when(case, patch):
    start, end = case.bounds
    first, last = local(case.date, 0), local(case.date, 23, 59, 59, 999999)
    event = NS(timezone_name="America/New_York", starts_at=start, ends_at=end)
    yield Probe({"event": event},
                f"{first:%d %b %Y %H:%M} – {local(case.date + DAY, 0):%d %b %Y %H:%M} {first:%Z}")
    same = NS(timezone_name="America/New_York", starts_at=start, ends_at=end - EDGE)  # one local day, two UTC days
    yield Probe({"event": same}, f"{first:%a %d %b %Y, %H:%M}–{last:%H:%M} {first:%Z}")


_WITNESSES = (
    ("card_designs.verification", "_count", card_check_day),
    ("hardware_requests.loan_event_notice", "annotate", loan_notice_window),
    ("integrations.email_templates_fablab", "_interval", fablab_interval),
    ("managed_hosting.trials", "remind", trial_reminder),
    ("payments.pay_links", "_send", pay_link_mail),
    ("payments.area_reminder", "send_reminder", area_reminder_day),
    ("payments.donations.views_staff_area", "DonationExportView.get", donation_export_name),
    ("machines.public_printer_stats", "_month_hours", printer_month_hours),
    ("events.views_embed", "_when", embed_when),
)
CASES = {key(module, name): point_adapter(key(module, name), witnesses) for module, name, witnesses in _WITNESSES}
DATABASE_CASES = {key("card_designs.verification", "_count"), key("managed_hosting.trials", "remind")}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/hardware_requests/loan_event_notice.py::annotate",  # no limit left: it prints the event window
)}
MOVED_DATABASE = set(MOVED_CASES) & set(DATABASE_CASES)
DATABASE_CASES = set(DATABASE_CASES) - set(MOVED_CASES)
