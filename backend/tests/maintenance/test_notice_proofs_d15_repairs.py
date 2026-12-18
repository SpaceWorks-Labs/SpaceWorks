"""D15 notice proofs, repairs: repair_dispatched, repair_quote_pending, room_outage.

Real producers: `dispatch.dispatch` (the staff "send to technician" action), `services_work.quote`, and
`service_state.set_state` (a room taken out of service over bookings). Assertions read the rows each producer
actually writes: the technician `EmailLog` for the dispatch, `maintenance.issue_report` and
`maintenance.room_outage` NotificationEnvelope rows for the other two.
"""

from datetime import timedelta

import pytest

from apps.bookings.services_bookings import create_booking
from apps.integrations.models import EmailLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.maintenance.models import TechnicianDispatch
from apps.maintenance.repairs import dispatch as dispatching, service_state, services_issues as svc, services_work
from apps.maintenance.repairs.errors import RepairsError
from apps.makerspaces.models import MakerspaceMembership
from tests.machines.certification_helpers import _member
from tests.maintenance.l16_helpers import external, tomorrow, world
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications,
              pytest.mark.area_machines, pytest.mark.area_bookings, pytest.mark.area_inventory]


@pytest.fixture(autouse=True)
def _inline_fanout(settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False


def only_manager_hears(w):
    """The world has a technician and an inventory manager too; stop their staff notices so the exact recipient
    set is the space manager alone (receives_notifications is the per-membership opt-out the resolver honours)."""
    MakerspaceMembership.all_tracks.filter(makerspace=w.space, user__in=[w.tech, w.im]).update(
        receives_notifications=False)


def opened(w):
    return svc.open_issue(w.manager, w.space, subject_type="inventory_product", subject=w.product,
                          title="Broken handle")


def test_repair_dispatched_emails_each_chosen_technician_once_and_a_refused_send_emails_nobody():
    w = world("d15-dispatch")
    issue, contact = opened(w), external(w)
    logs = EmailLog.objects.filter(makerspace=w.space, event="repair_dispatched")
    assert logs.count() == 0
    # No consent for Telegram: the whole send is refused before anything goes out.
    with pytest.raises(RepairsError) as refused:
        dispatching.dispatch(w.manager, issue, contact_ids=[contact.pk], channel_names=["telegram"])
    assert refused.value.detail["code"] == "technician_no_consent"
    assert logs.count() == 0 and not TechnicianDispatch.objects.filter(issue=issue).exists()
    rows = dispatching.dispatch(w.manager, issue, contact_ids=[contact.pk])
    assert [(row.contact_id, row.channel, row.status) for row in rows] == [(contact.pk, "email", "delivered")]
    assert [(log.to_email, log.audience, log.stream, log.feature) for log in logs] == [
        ("ravi@example.test", "staff", "maintenance", "maintenance")]
    # A closed issue refuses a further dispatch, and nothing more is mailed.
    type(issue).objects.filter(pk=issue.pk).update(state="fixed")
    with pytest.raises(RepairsError) as closed:
        dispatching.dispatch(w.manager, issue, contact_ids=[contact.pk])
    assert closed.value.detail["code"] == "issue_state_invalid"
    assert logs.count() == 1


def test_repair_quote_pending_reaches_the_space_manager_once_and_a_refused_quote_reaches_nobody():
    w = world("d15-quote")
    only_manager_hears(w)
    plain = make_member("d15-quote-plain", w.space, membership_role="member")
    issue = opened(w)
    svc.assign(w.manager, issue, myself=True)
    rows = NotificationEnvelope.objects.filter(makerspace=w.space, source_kind="maintenance.issue_report",
                                               event="repair_quote_pending", source_id=str(issue.pk))
    assert rows.count() == 0
    services_work.quote(w.manager, issue, amount="450.00", currency="inr")
    assert list(rows.values_list("recipient_id", "audience", "feature")) == [
        (w.manager.pk, "staff", "hardware_requests")]
    assert plain.pk not in set(rows.values_list("recipient_id", flat=True))
    # A closed repair refuses the quote, so no second notice is written.
    type(issue).objects.filter(pk=issue.pk).update(state="fixed")
    with pytest.raises(RepairsError) as refused:
        services_work.quote(w.manager, issue, amount="500.00", currency="inr")
    assert refused.value.detail["code"] == "issue_state_invalid"
    assert rows.count() == 1


def test_room_outage_tells_each_booker_and_the_manager_once_and_a_replay_or_restore_adds_nothing():
    w = world("d15-outage")
    only_manager_hears(w)
    first, _ = _member(w.space, "d15-outage-a")
    second, _ = _member(w.space, "d15-outage-b")
    start, end = tomorrow()
    create_booking(w.room, member=first, actor=first, starts_at=start, ends_at=end)
    create_booking(w.room, member=second, actor=second, starts_at=start + timedelta(hours=2),
                   ends_at=end + timedelta(hours=2))
    rows = NotificationEnvelope.objects.filter(makerspace=w.space, source_kind="maintenance.room_outage",
                                               event="room_outage")
    assert rows.count() == 0

    def heard():
        return {audience: sorted(rows.filter(audience=audience).values_list("recipient_id", flat=True))
                for audience in ("requester", "staff")}

    result = service_state.set_state(w.manager, w.space, subject_type="bookable_space", subject=w.room,
                                    in_service=False, reason="Flooded")
    expected = {"requester": sorted([first.pk, second.pk]), "staff": [w.manager.pk]}
    assert heard() == expected
    # The same outage announced again reserves the same intents: no duplicate for anybody.
    from apps.maintenance.repairs.notify import bookers_outage
    bookers_outage(result["outage"], list(result["bookings"]))
    assert heard() == expected
    # Putting the room back in service is not an outage: nothing new is announced.
    service_state.set_state(w.manager, w.space, subject_type="bookable_space", subject=w.room, in_service=True)
    assert heard() == expected
