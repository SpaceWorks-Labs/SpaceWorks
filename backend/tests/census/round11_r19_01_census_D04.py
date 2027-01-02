"""Round 19 shard 01 (decisions 627, 627-elapsed, 760): the three reminder nudges (payment pending, application waiting, grace ending) and their wording.

Every operation reads ONE stored instant per window against the clock; the nudge windows are ELAPSED durations (48 h / 3 d / 60 d lookback) by design,
so the boundary is the exact microsecond.  The module/feature gate (``_lifecycle_mail``) and the renewal-eligibility router (``_grace_terms``) are not
the subject, so they are pinned open; the tenant scoping, owner-liveness and window arithmetic are real.

* ``discover_payments``     ``created_at <= now - 48 h`` (INCLUSIVE) and ``created_at >= now - 60 d`` (INCLUSIVE lookback); the due instant is ``created_at + 48 h``
* ``_payment_current`` / ``build_payment``  current only once ``now >= created_at + 48 h`` AND the reminder's ``due_at`` equals that instant exactly
* ``discover_applications`` ``created_at <= now - 3 d`` and ``>= now - 180 d``; ``_application_current`` / ``build_application`` as above plus ``expires_at <= now`` kills it
* ``discover_grace`` / ``_grace_current`` / ``build_grace``  inside ``[grace_end - 1 d, grace_end)`` and only for a term that ended within the 60-day lookback
* ``_eligible_with.eligible``  the notification-time re-check agrees with ``_payment_current`` at the instant
* ``reminder_wording.subject_values``  the due date printed is the SPACE-local date of the term end / grace end
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r19_world_census_D04 import DAY, EDGE, plain, make, mk_world, refetched, stored, tenants, with_stamps
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_N = "integrations.reminder_nudges"
HOURS48, LOOKBACK = timedelta(hours=48), timedelta(days=60)
WAIT3 = timedelta(days=3)


def _gates(patch):
    from apps.integrations import reminder_nudges
    patch.setattr(reminder_nudges, "_lifecycle_mail", lambda space: True)


def _grace_terms_open(patch):
    from apps.integrations import reminder_nudges
    from apps.makerspaces.models import MembershipTerm
    _gates(patch)
    patch.setattr(reminder_nudges, "_grace_terms", lambda space: MembershipTerm.objects.filter(membership__makerspace_id=space.pk))


_payment = refetched(make("apps.payments.models.Payment", "created_at", status="pending", subject_type="membership_term", subject_id=lambda tenant, value: tenant.world.term.pk,
                          member=lambda tenant, value: tenant.member, amount=1, currency="usd"))
_application = refetched(make("apps.makerspaces.models.MembershipRequest", "created_at", kind="request", state="requested",
                              user=lambda tenant, value: tenant.member))
_application_expiring = with_stamps(_application, created_at=lambda tenant, value: value - 10 * DAY, expires_at=lambda tenant, value: value)


def _term(grace_after_end, ends_before_value):
    """The tenant's one persisted term: ends ``ends_before_value`` before ``value`` and grace runs to ``value + grace_after_end``."""
    def build(tenant, value):
        from apps.makerspaces.models import MembershipTerm
        term = tenant.world.term
        MembershipTerm.objects.filter(pk=term.pk).update(starts_at=value - ends_before_value - 400 * DAY, ends_at=value - ends_before_value,
                                                         grace_until=value + grace_after_end)
        term.refresh_from_db()
        return term
    return build


def _subjects(result):
    return [subject.subject.split(":")[0] for subject in result]  # a grace subject also carries the last day


def _call_discover(invoke, tenant, at, row):
    return _subjects(invoke(tenant.space, at, 100, None))


def _due_of(row, after):
    return type(row).objects.get(pk=row.pk).created_at + after


def _payment_reminder(row):
    return NS(subject=str(row.pk), due_at=_due_of(row, HOURS48))


def _application_reminder(row):
    return NS(subject=str(row.pk), due_at=_due_of(row, WAIT3))


def _grace_reminder(row):
    from apps.makerspaces.membership_renewals import grace_end
    return NS(pk=0, subject=str(row.pk), due_at=grace_end(row) - DAY, claim_token=uuid4())


def _current(reminder_of, *, wrong_due=True):
    def call(invoke, tenant, at, row):
        reminder = reminder_of(row)
        got = invoke(tenant.space, reminder, at)
        if got is not None and wrong_due:
            assert invoke(tenant.space, NS(subject=reminder.subject, due_at=reminder.due_at + EDGE), at) is None  # the due instant must match exactly
        return got
    return call


def _build(reminder_of):
    def call(invoke, tenant, at, row):
        return invoke(tenant.space, reminder_of(row), at, None) is not None
    return call


def _row(name, checks, call, **options):
    options.setdefault("prepare", _gates)
    return key(_N, name), stored(key(_N, name), checks, call, **options)


def _eligible(case, patch):
    """The closure ``_eligible_with`` builds: the envelope is eligible exactly while ``_payment_current`` is (``now >= created_at + 48 h``)."""
    from apps.integrations import reminder_nudges
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.notifications_p2 import revision
    from tests.census.round11_mk_world_census_D04 import fill
    end = case.bounds[1]
    own, _ = tenants(mk_world(case))
    _gates(patch)
    payment = _payment(own, end - HOURS48)
    reminder = fill(ReminderSchedule, own.ctx, makerspace=own.space, source="membership.payment_pending", subject=str(payment.pk), kind="payment_pending",
                    offset_seconds=0, due_at=end, remind_at=end)
    envelope = NS(context={"reminder_id": reminder.pk}, makerspace=own.space, makerspace_id=own.space.pk, recipient_id=own.member.pk,
                  source_id=str(payment.pk), revision=revision(payment.pk, payment.created_at, reminder.pk))
    check = reminder_nudges._eligible_with(reminder_nudges._payment_current, lambda p: p.created_at, lambda p: p.member)
    for at, want in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        assert check(envelope) is want, (case.name, at)
    freeze(patch, end)
    assert check(NS(**{**vars(envelope), "recipient_id": own.member.pk + 1})) is False, case.name
    assert check(NS(**{**vars(envelope), "source_id": str(payment.pk + 1)})) is False, case.name


def _subject_values(invoke, case, patch):
    """The due date in the wording is the space-local calendar date of the term end (a UTC date would be a day off at local midnight)."""
    from apps.makerspaces.models import MembershipTerm
    w = mk_world(case)
    start, end = case.bounds
    day = case.date
    member = w.member
    for ends, grace_until, event, want in ((start, end, "renewal_due", day), (start - EDGE, end, "renewal_due", day - DAY),
                                           (start, end - EDGE, "grace_started", day), (start, end, "grace_started", day + DAY)):
        MembershipTerm.objects.filter(pk=w.term.pk).update(starts_at=ends - 400 * DAY, ends_at=ends, grace_until=grace_until)
        values = invoke(w.space, member, "membership.term", event, str(w.term.pk))
        assert values["due_date"] == want.isoformat(), (case.name, event, ends, values["due_date"])
        assert values["plan"] == w.plan.name
    assert invoke(w.space, member, "reminder.application_waiting", "request_pending", "1")["due_date"] == ""


def _grace(name, checks, call, **options):
    return _row(name, checks, call, prepare=_grace_terms_open, scoped=False, **options)  # the stranger world has no term to stamp


_PAY_CHECKS = ((_payment, "due_lte", HOURS48), (_payment, "live_gte", LOOKBACK))
_APP_CHECKS = ((_application, "due_lte", WAIT3), (_application, "live_gte", 3 * LOOKBACK))
_GRACE_DISCOVER = ((_term(DAY, 3 * DAY), "due_lte", timedelta(0)), (_term(DAY, 3 * DAY), "live_gt", DAY),
                   (_term(61 * DAY, timedelta(0)), (False, True, False), 60 * DAY))
CASES = dict((
    _row("discover_payments", _PAY_CHECKS, _call_discover, expect=lambda row: str(row.pk), scoped=False),
    _row("_payment_current", ((_payment, "due_lte", HOURS48),), _current(_payment_reminder), scoped=False),
    _row("build_payment", ((_payment, "due_lte", HOURS48),), _build(_payment_reminder), flag=True, scoped=False),  # the payment subject is the tenant's own term
    _row("discover_applications", _APP_CHECKS, _call_discover, expect=lambda row: str(row.pk)),
    _row("_application_current", ((_application, "due_lte", WAIT3), (_application_expiring, "live_gt", timedelta(0))),
         _current(_application_reminder)),
    _row("build_application", ((_application, "due_lte", WAIT3), (_application_expiring, "live_gt", timedelta(0))),
         _build(_application_reminder), flag=True),
    _grace("discover_grace", _GRACE_DISCOVER, _call_discover, expect=lambda row: str(row.pk)),
    _grace("_grace_current", ((_term(DAY, 3 * DAY), "due_lte", timedelta(0)), (_term(DAY, 3 * DAY), "live_gt", DAY)), _current(_grace_reminder)),
    _grace("build_grace", ((_term(DAY, 3 * DAY), "due_lte", timedelta(0)), (_term(DAY, 3 * DAY), "live_gt", DAY)), _build(_grace_reminder), flag=True),
))
CASES[key(_N, "_eligible_with.eligible")] = plain(key(_N, "_eligible_with.eligible"), _eligible)
_WORDING = key("integrations.reminder_wording", "subject_values")
CASES[_WORDING] = callable_case(_WORDING, _subject_values)
DATABASE_CASES = set(CASES)
