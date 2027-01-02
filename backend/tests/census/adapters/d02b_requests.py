"""Second-request states for the award and direct-booking routes (split from d02b_chain for the file ceiling)."""

def second_request(world):
    """A second member's submitted request with no award yet: what an award or direct booking decides.

    The first request already holds an accepted award, which is immutable (accepted_award_immutable).
    The URL selector ``request_id`` resolves through ``world.objects['request']``; the model labels are re-pointed
    so local_row(GrantRequest) stays unambiguous.
    """
    from types import SimpleNamespace
    from tests.census.adapters.d02b_chain import AMOUNT, boundary, chain, cmd, session
    from apps.event_reimbursements import request_workflow
    from apps.event_reimbursements.models import GrantRequest
    from tests.event_reimbursements.helpers import block
    from tests.events.checkin_helpers import make_member, register
    objs = chain(world)
    event, programme = objs["event"], objs["programme"]
    held = world.objects.get("d02b_second")
    if held is not None:
        held.refresh_from_db()
        return held
    owner = make_member(world.space, username="d02b-second")
    register(event, owner)
    with boundary(world):
        request_workflow.submit(event_id=event.pk, actor=owner, request=session(owner, surface="member"), data=cmd(
            reimbursement_request=block(SimpleNamespace(programme=programme, event=event), AMOUNT)))
    row = GrantRequest.objects.get(event=event, member=owner)
    world.objects.update({"event_reimbursements.GrantRequest": row, "grant_request": row, "request": row, "d02b_second": row})
    return row


def booked(world):
    """Travel the organiser booked directly (real writer): the cancel route's precondition."""
    from datetime import date
    from tests.census.adapters.d02b_chain import boundary, cmd, session
    from apps.event_reimbursements import direct_booking
    row = second_request(world)
    pool = world.objects["pool"]
    if row.state == "awarded":
        return row
    pool.refresh_from_db()
    with boundary(world):
        direct_booking.record(request=session(world.actor, reauth=True), event_id=row.event_id, request_id=row.pk,
            data=cmd(row.version, expected_pool_version=pool.version, amount_minor=5000, currency="INR",
                     vendor="D02 Air", booked_on=date.today(), method="cash", reference="D02-BOOKED"))
    row.refresh_from_db()
    return row
