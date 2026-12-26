"""One person with two live places at one event, which 0.9.3 allowed once a place was marked attended.

``events.0043`` keeps one and cancels the others; the preflight names them first. Both use the order here:
a paid charge, then attended, then a certificate, then an open charge, then registered over waitlisted over
waiting for approval, then the oldest. A paid place therefore never loses to an unpaid one.

The cancelled place gets ``cancelled_at``, and its unpaid charge is cancelled. A second paid place stays
paid; the refund sweep offers it back in full (``events.refund_sweep.cancel_reason``). Certificates and
check-in times stay as they are.
"""

import logging

logger = logging.getLogger(__name__)

# The statuses of which the new rule allows one for each person and event.
LIVE = "('pending_approval', 'registered', 'waitlisted', 'attended')"
OF_PLACE = "p.subject_type = 'event_registration' AND p.subject_id = r.id"
PAID = f"EXISTS (SELECT 1 FROM payments_payment p WHERE {OF_PLACE} AND p.status IN ('paid_online', 'paid_offline'))"
OPEN_CHARGE = f"EXISTS (SELECT 1 FROM payments_payment p WHERE {OF_PLACE} AND p.status = 'pending')"


def ranked_places(money):
    """Every live place of a person, with its rank (1 stays) and how many places the person holds there."""
    paid = f"CASE WHEN {PAID} THEN 1 ELSE 0 END" if money else "0"
    unpaid = f"CASE WHEN {OPEN_CHARGE} THEN 1 ELSE 0 END" if money else "0"
    group = "PARTITION BY r.event_id, r.member_id"
    return f"""
        SELECT r.id, r.event_id, r.member_id, r.status, {paid} AS paid, {unpaid} AS unpaid,
               COUNT(*) OVER ({group}) AS places,
               ROW_NUMBER() OVER ({group} ORDER BY
                   {paid} DESC,
                   CASE WHEN r.status = 'attended' THEN 0 ELSE 1 END,
                   CASE WHEN EXISTS (SELECT 1 FROM events_eventattendancecertificate c
                                     WHERE c.registration_id = r.id) THEN 0 ELSE 1 END,
                   {unpaid} DESC,
                   CASE r.status WHEN 'registered' THEN 0 WHEN 'waitlisted' THEN 1 ELSE 2 END,
                   r.id) AS place
        FROM events_eventregistration r
        WHERE r.member_id IS NOT NULL AND r.status IN {LIVE}
    """


def cancel_extra_places(cursor, money):
    """Cancel every extra place and its unpaid charge; one log line each. Returns how many places."""
    cursor.execute(f"SELECT ranked.id FROM ({ranked_places(money)}) ranked WHERE ranked.place > 1 ORDER BY ranked.id")
    losers = [row[0] for row in cursor.fetchall()]
    for pk in losers:
        cursor.execute("UPDATE events_eventregistration SET status = 'cancelled', cancelled_at = CURRENT_TIMESTAMP"
                       " WHERE id = %s", [pk])
        charges = []
        if money:
            cursor.execute("SELECT id, status FROM payments_payment"
                           " WHERE subject_type = 'event_registration' AND subject_id = %s ORDER BY id", [pk])
            charges = cursor.fetchall()
            cursor.execute("UPDATE payments_payment SET status = 'canceled', updated_at = CURRENT_TIMESTAMP"
                           " WHERE subject_type = 'event_registration' AND subject_id = %s AND status = 'pending'", [pk])
        logger.warning("Cancelled extra event registration %s; charges: %s", pk, ", ".join(
            f"{charge} ({'was pending, now canceled' if status == 'pending' else status})"
            for charge, status in charges) or "none")
    return len(losers)


def duplicate_place_notice(cursor, money):
    cursor.execute(f"""
        SELECT p.event_id, e.title, u.username, p.id, p.status, p.place, p.paid, p.unpaid
        FROM ({ranked_places(money)}) p
        JOIN events_event e ON e.id = p.event_id
        JOIN accounts_user u ON u.id = p.member_id
        WHERE p.places > 1
        ORDER BY p.event_id, u.username, p.place
    """)
    rows = cursor.fetchall()
    if not rows:
        return []
    lines = ["Note (the update goes on): where one person has two places at an event, it keeps one and cancels "
             "the other; nothing is deleted."]
    for event, title, username, pk, status, place, paid, unpaid in rows:
        verb = "keeps" if place == 1 else "cancels"
        follow = ""
        if place > 1 and paid:
            follow = "; it was paid too, so a refund is offered for staff to decide"
        elif place > 1 and unpaid:
            follow = "; its unpaid charge is cancelled"
        lines.append(f"  event {event} ({title}): {username}, {verb} registration {pk} ({status}){follow}")
    return lines
