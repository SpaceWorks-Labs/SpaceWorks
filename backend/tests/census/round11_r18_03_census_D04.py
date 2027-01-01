"""Round 18 shard 03 (decisions 627, 760): events stored-instant rows (a card-design reconcile window, a ticket transfer offer, the pay window) and the grace-ending nudge window.

* ``reminder_nudges._grace_window``  (``grace_end - 1 day, grace_end``) when ``grace_end - term.ends_at > 1 day`` (STRICT)

* ``id_cards.reconcile_due``  an event is reconciled while ``ends_at >= now - 1 day`` (INCLUSIVE; the one-day grace is an ELAPSED duration by design) and a published card design exists
* (``transfers.find_offer`` and ``pay_window.open_for`` are already registered by another case group: a duplicate key fails the registry, so they are not repeated here)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r18_world_census_D04 import probes
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key

_E = "events."


def _event_with_design(tenant, value):
    from apps.card_designs.models import CardDesign
    from apps.events.models import Event
    event = fill(Event, tenant.ctx, makerspace=tenant.space, status="published", starts_at=value - timedelta(days=2), ends_at=value)
    fill(CardDesign, tenant.ctx, makerspace=tenant.space, domain="event_card", event=event, published_document={"v": 1}, published_revision=1)
    return event


def _reconcile(invoke, tenant, at, row):
    from apps.makerspaces.models import Makerspace
    with mock.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda feature, *_rest: [s.pk for s in Makerspace.objects.all()]):
        return invoke()


def grace_window(invoke, case, patch):
    """The grace-ending nudge window is the ELAPSED day before ``grace_end`` and exists only when the grace outlasts one day."""
    _, end, _ = probes(case)
    term = NS(ends_at=end - timedelta(days=3), grace_until=end)
    assert invoke(term) == (end - timedelta(days=1), end), case.name
    assert invoke(NS(ends_at=end - timedelta(days=1), grace_until=end)) is None, case.name  # exactly one day of grace: no separate nudge
    assert invoke(NS(ends_at=end - timedelta(days=1) - timedelta(microseconds=1), grace_until=end)) is not None, case.name


def join_body(invoke, case, patch):
    """Decision 627 defect FIXED: "Please finish it by DATE" printed the UTC date of ``form_due_at``; it is the SPACE-local date (the due instant 23:59:59.999999 local is still that day)."""
    from tests.census.round11_r18_world_census_D04 import day_of, member_world
    w = member_world(case)
    start, end, _ = probes(case)
    day = day_of(case)
    for due, local in ((start, day), (end - timedelta(microseconds=1), day), (end, day + timedelta(days=1))):
        row = NS(makerspace=w.space, form_due_at=due, hold_note="", pk=1)
        text = invoke(row, "accepted_awaiting_form")["text"]
        assert f"by {local.isoformat()}." in text, (case.name, due, text)
    assert "by " not in invoke(NS(makerspace=w.space, form_due_at=None, hold_note="", pk=1), "accepted_awaiting_form")["text"], case.name


def _case(module, name, checks, call, **options):
    operation = key(module, name)
    return operation, liveness(operation, checks, call, **options)


CASES = dict((
    _case(_E + "id_cards", "reconcile_due", ((_event_with_design, "live_gt", timedelta()),), _reconcile, scoped=False),
))
CASES[key("makerspaces.notifications_p2_members_join", "join_body")] = callable_case(
    key("makerspaces.notifications_p2_members_join", "join_body"), join_body)
CASES[key("integrations.reminder_nudges", "_grace_window")] = callable_case(key("integrations.reminder_nudges", "_grace_window"), grace_window)
DATABASE_CASES = {name for name in CASES if "reminder_nudges" not in name}  # join_body reads the persisted space URL
