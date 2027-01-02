"""Round 36, shard 01 (decisions 627, 760, 1016, 1032): the certification notices of the RETIRED ``machines.certification_reminders`` capability - PREMISE proofs.

``machines.certifications`` and ``machines.certification_reminders`` are in ``capability_definitions.RETIRED_FEATURES`` (decision 319) and ``configuration_feature_enabled`` answers False for a retired key
(``capability_eligibility.py``), whatever the space has stored. The ONLY producers of an ``expiring`` / ``expired`` certification envelope (``machines.certification``) and of the
``machines.certification_summary`` digest envelope are the two reminder sources ``machines.certification_expiry`` / ``machines.certification_digest`` (``reminder_registry._production_sources``),
and both carry ``feature="machines.certification_reminders"``; ``reminder_sweeper._source_enabled`` refuses a source whose feature reads off. So the time-bearing branches below can never run:

* ``notifications_p2_certifications.eligible``       the reminder branch (``reminder_time <= now``, ``expires_at <= now`` against the event) needs an ``expiring`` / ``expired`` envelope
* ``notifications_p2_certifications.render_digest``  ``counts(..., now)`` (the 14-day ``expires_at`` window) needs a digest envelope

Both are proven as time-independent refusals in all five scenarios: a space that STORES the retired switch and holds a grant expiring at the scenario's New York day end gets no reminder schedule and
no envelope from a sweep at the reminder time and one microsecond either side of the expiry. When the feature is reinstated the sweep produces them and this case goes red, to be replaced
by the real boundary proof of ``eligible`` / ``render_digest``.
"""
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

FEATURE = "machines.certification_reminders"
SOURCES = ("machines.certification_expiry", "machines.certification_digest")
KINDS = ("machines.certification", "machines.certification_summary")


def _premise(case, patch):
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.machines import reminders_certifications
    from apps.machines.models import CertificationGrant
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.platform import feature_enabled
    from apps.operations import reminder_registry
    from apps.operations.models_reminders import ReminderSchedule
    from apps.operations.reminder_sweeper import run_reminder_sweep
    from tests.machines.test_certification_reminders import world
    patch.setattr("apps.integrations.notification_outbox.enqueue", lambda pk: None)
    space, _kind, member, cert = world("r36-cert-" + uuid4().hex[:8], "America/New_York")
    space = Makerspace.objects.get(pk=space.pk)
    assert FEATURE in space.enabled_features and feature_enabled(space, FEATURE) is False, (case.name, "stored, yet retired features read off")
    by_key = {source.key: source for source in reminder_registry.registered_sources()}
    assert all(by_key[name].feature == FEATURE for name in SOURCES), (case.name, "both producers are gated on the retired switch")
    end = case.bounds[1]
    grant = CertificationGrant.objects.create(certification_type=cert, membership=member, expires_at=end)
    due = reminders_certifications.reminder_time(space, grant, "expiring")
    for at in (due - EDGE, due, end - EDGE, end, end + EDGE):
        counts = run_reminder_sweep(now=at, source_keys=SOURCES)
        assert counts["dispatched"] == 0 and counts["failed"] == 0, (case.name, at, counts)
        assert not ReminderSchedule.objects.filter(makerspace=space, source__in=SOURCES).exists(), (case.name, at, "no reminder is scheduled")
        assert not NotificationEnvelope.objects.filter(makerspace=space, source_kind__in=KINDS).exists(), (case.name, at, "no envelope exists")


def eligible(invoke, case, patch):
    _premise(case, patch)


def render_digest(invoke, case, patch):
    _premise(case, patch)


_K = (("machines.notifications_p2_certifications", "eligible", eligible), ("machines.notifications_p2_certifications", "render_digest", render_digest))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset(CASES)  # a reminder sweep claims in autocommit
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
