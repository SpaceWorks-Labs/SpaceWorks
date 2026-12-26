"""One person with two live places at one event, which 0.9.3 allowed once a place was marked attended.

``events.0043`` keeps one and cancels the others; the preflight names them first. Both use the order here:
attended, then a certificate, then a recorded charge, then registered over waitlisted over waiting for
approval, then the oldest. Only the status changes: certificates, check-ins and charges stay as they are.
"""

# The statuses of which the new rule allows one for each person and event.
LIVE = "('pending_approval', 'registered', 'waitlisted', 'attended')"
CHARGE = ("EXISTS (SELECT 1 FROM payments_payment p"
          " WHERE p.subject_type = 'event_registration' AND p.subject_id = r.id)")


def ranked_places(money):
    """Every live place of a person, with its rank (1 stays) and how many places the person holds there."""
    charged = f"CASE WHEN {CHARGE} THEN 1 ELSE 0 END" if money else "0"
    group = "PARTITION BY r.event_id, r.member_id"
    return f"""
        SELECT r.id, r.event_id, r.member_id, r.status, {charged} AS charged,
               COUNT(*) OVER ({group}) AS places,
               ROW_NUMBER() OVER ({group} ORDER BY
                   CASE WHEN r.status = 'attended' THEN 0 ELSE 1 END,
                   CASE WHEN EXISTS (SELECT 1 FROM events_eventattendancecertificate c
                                     WHERE c.registration_id = r.id) THEN 0 ELSE 1 END,
                   {charged} DESC,
                   CASE r.status WHEN 'registered' THEN 0 WHEN 'waitlisted' THEN 1 ELSE 2 END,
                   r.id) AS place
        FROM events_eventregistration r
        WHERE r.member_id IS NOT NULL AND r.status IN {LIVE}
    """


def cancel_extra_places(cursor, money):
    """One statement; returns how many places were cancelled."""
    cursor.execute(f"""
        UPDATE events_eventregistration SET status = 'cancelled'
        WHERE id IN (SELECT ranked.id FROM ({ranked_places(money)}) ranked WHERE ranked.place > 1)
    """)
    return cursor.rowcount


def duplicate_place_notice(cursor, money):
    cursor.execute(f"""
        SELECT p.event_id, e.title, u.username, p.id, p.status, p.place, p.charged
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
    for event, title, username, pk, status, place, charged in rows:
        verb = "keeps" if place == 1 else "cancels"
        follow = "; a charge is recorded on it, check that after the update" if charged and place > 1 else ""
        lines.append(f"  event {event} ({title}): {username}, {verb} registration {pk} ({status}){follow}")
    return lines
