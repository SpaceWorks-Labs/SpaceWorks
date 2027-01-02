"""Round 35 shard 02 (decisions 627, 760, 1016): member activity registrations, the card-photo clean-up stamp and the join funnel window, in the persisted New York world (``mk_world``).

* ``makerspaces.member_activity_service._event_registrations``  (a) the feedback form is offered once the event has ended, ``event.ends_at <= now`` (inclusive; open survey, published event, attended registration);
  (b) ``can_cancel`` holds only while ``now < starts_at - cancellation_cutoff_hours`` (strict; elapsed hours). The same ``liveness`` builder as the stored-instant rows, over the member's own registration.
* ``makerspaces.member_card_storage.replace_photo_bytes``  the accepted background clean-up stamps ``photo_consent_at`` with the clock exactly once (``photo_consent_at or now``): a card with no photo yet (the all-or-nothing photo constraint allows no consent only then) is stamped at the call
  instant, a card that already holds consent keeps its older instant and version; the reprint mark takes the call instant. Image re-encode and object store are doubled (``tests/card_designs`` recipe).
* ``makerspaces.reports_join_funnel.build_join_funnel``  an attendee counts when the first attended event ENDS inside ``[from, to)`` (inclusive start, strict end); the row's ``period`` is the space-LOCAL date of ``from``.
  World: ``tests/events/test_join_funnel_223._world`` (events + ``join_funnel`` on) with a New York zone.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import ZERO, freeze, liveness
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)


def _registration(tenant, value, *, status, **event):
    from apps.events.models import EventRegistration
    from tests.events.checkin_helpers import make_event, register
    window = {"starts_at": value - 2 * HOUR, "ends_at": value}
    window.update(event)
    row = register(make_event(tenant.space, **window), tenant.member, status=status)
    assert row.status == status
    return row


def _feedback_row(tenant, value):
    from apps.events.models import EventFeedbackSurvey, EventRegistration
    row = _registration(tenant, value, status=EventRegistration.Status.ATTENDED)
    EventFeedbackSurvey.objects.create(event=row.event, title="Feedback", is_open=True, questions=[
        {"id": "score", "label": "Score", "type": "number", "options": [], "required": False}])
    return row


def _cancel_row(tenant, value):
    from apps.events.models import EventRegistration
    return _registration(tenant, value, status=EventRegistration.Status.REGISTERED, starts_at=value + DAY,
                         ends_at=value + DAY + 2 * HOUR, cancellation_cutoff_hours=24)


def _flagged(invoke, tenant, at, row):
    """Either flag: the feedback row is attended (never cancellable) and the cancel row has not ended (no feedback)."""
    return [item["registration_id"] for item in invoke(tenant.space, tenant.member) if item["feedback_available"] or item["can_cancel"]]


def card_photo(invoke, case, patch):
    from apps.card_designs import stored_photo, storage as card_storage
    from apps.makerspaces.models import MemberCard
    world = mk_world(case)
    end = case.bounds[1]
    stored = []
    patch.setattr(stored_photo, "normalise", lambda data, **kw: (data, 1, 1, "#ffffff"))
    patch.setattr(card_storage, "put_bytes", lambda object_key, data, mime: stored.append(object_key))
    def member_card():  # a card is live only while it belongs to a membership
        from tests.census.round11_r8_world_census_D04 import new_user
        from tests.fixed_roles.helpers import assign_builtin_roles
        membership = assign_builtin_roles(new_user("card"), world.space, "member")
        return MemberCard.objects.create(makerspace=world.space, membership=membership,
                                         card_number=uuid4().int % 2_000_000_000 + 1)

    for at in (end - EDGE, end, end + EDGE):
        fresh = member_card()
        old = at - 90 * DAY
        kept = member_card()
        MemberCard.objects.filter(pk=kept.pk).update(
            photo_object_key=f"member-cards/{world.space.pk}/old{uuid4().hex}", photo_content_type="image/png", photo_size_bytes=3,
            photo_consent_at=old, photo_consent_version="2025-01")
        freeze(patch, at)
        card = invoke(world.actor, fresh, b"png-bytes")
        card.refresh_from_db()
        assert (card.photo_consent_at, card.photo_reprint_marked_at) == (at, at), (case.name, at)
        assert card.photo_consent_version and card.photo_content_type == "image/png", (case.name, at)
        card = invoke(world.actor, kept, b"png-bytes")
        card.refresh_from_db()
        assert (card.photo_consent_at, card.photo_consent_version, card.photo_reprint_marked_at) == (old, "2025-01", at), (case.name, at)
    assert stored, case.name


def funnel(invoke, case, patch):
    from apps.events.models import EventRegistration
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import make_event, register
    from tests.events.test_join_funnel_223 import _world
    from tests.makerspaces.test_membership_j1 import user
    end = case.bounds[1]
    space = _world("r35jf-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space = Makerspace.objects.get(pk=space.pk)
    visitor = user("r35jf-" + uuid4().hex[:8])
    register(make_event(space, starts_at=end - 3 * HOUR, ends_at=end), visitor, status=EventRegistration.Status.ATTENDED)
    for window, wanted in (((end, end + DAY), 1), ((end - DAY, end), 0), ((end + EDGE, end + DAY), 0), ((end - DAY, end + EDGE), 1)):
        records = invoke(space.pk, date_range=window).records
        assert [row["attendees"] for row in records] == [wanted], (case.name, window, records)
        assert records[0]["period"] == window[0].astimezone(__import__("zoneinfo").ZoneInfo("America/New_York")).date(), (case.name, window)


_M, _C, _J = (key("makerspaces.member_activity_service", "_event_registrations"), key("makerspaces.member_card_storage", "replace_photo_bytes"),
              key("makerspaces.reports_join_funnel", "build_join_funnel"))
CASES = {
    _M: liveness(_M, ((_feedback_row, "due_lte", ZERO), (_cancel_row, "live_gt", ZERO)), _flagged, scoped=False, flag=True),
    _C: callable_case(_C, card_photo),
    _J: callable_case(_J, funnel),
}
DATABASE_CASES = set(CASES)
