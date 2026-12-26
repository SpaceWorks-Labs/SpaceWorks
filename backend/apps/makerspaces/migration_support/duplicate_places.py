"""One person with two live places at one event, which 0.9.3 allowed once a place was marked attended.

``events.0043`` keeps one and cancels the others; the preflight names them first. Both use the order here:
a paid charge, then attended, then a certificate, then an open charge, then registered over waitlisted over
waiting for approval, then the oldest. A paid place therefore never loses to an unpaid one.

The cancelled place gets ``cancelled_at``, and its unpaid charge is cancelled. A second paid place stays
paid, and ``payments.0067`` opens a full refund case for it, which staff approve or decline. Certificates and
check-in times stay as they are. The updater shows the lines that start with ``REPORT_PREFIX``.
"""

from apps.makerspaces.migration_support.early_release import REPORT_PREFIX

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
    """Cancel every extra place and its unpaid charge. Returns one report line for each place: ids only."""
    cursor.execute(f"SELECT ranked.id FROM ({ranked_places(money)}) ranked WHERE ranked.place > 1 ORDER BY ranked.id")
    losers = [row[0] for row in cursor.fetchall()]
    lines = []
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
        named = ", ".join(f"{charge} ({'was pending, now canceled' if status == 'pending' else status})"
                          for charge, status in charges) or "none"
        lines.append(f"{REPORT_PREFIX}cancelled extra event registration {pk}; charges: {named}")
    return lines


def open_refund_cases(apps, cursor):
    """A full refund case, the one a staff cancellation gets, for each paid place the update cancelled.

    Only the update itself has set ``cancelled_at`` on a 0.9.x server. Nothing is paid back here.
    """
    cursor.execute(f"""
        SELECT r.id, own.id FROM events_eventregistration r
        JOIN payments_payment own ON own.subject_type = 'event_registration' AND own.subject_id = r.id
        WHERE r.status = 'cancelled' AND r.cancelled_at IS NOT NULL AND r.member_id IS NOT NULL
          AND own.status IN ('paid_online', 'paid_offline')
          AND NOT EXISTS (SELECT 1 FROM payments_refundcase c WHERE c.payment_id = own.id)
          AND EXISTS (SELECT 1 FROM events_eventregistration kept
                      JOIN payments_payment p ON p.subject_type = 'event_registration' AND p.subject_id = kept.id
                      WHERE kept.event_id = r.event_id AND kept.member_id = r.member_id AND kept.status IN {LIVE}
                        AND p.status IN ('paid_online', 'paid_offline'))
        ORDER BY r.id, own.id
    """)
    found = cursor.fetchall()
    lines = []
    for registration, pk in found:
        Payment, Refund, Case = (apps.get_model("payments", name) for name in ("Payment", "Refund", "RefundCase"))
        payment = Payment.objects.get(pk=pk)
        returned = sum(Refund.objects.filter(payment_id=pk, status__in=("pending", "succeeded"))
                       .values_list("amount", flat=True))
        balance = payment.amount - returned
        if balance <= 0:
            continue
        case = Case.objects.create(
            payment_id=pk, kind="due", area="events", reason_code="staff_cancelled", due_amount=balance,
            policy_snapshot={"rule": "staff_cancelled_full", "currency": payment.currency,
                             "paid": str(payment.amount), "already_refunded": str(returned), "balance": str(balance)})
        lines.append(f"{REPORT_PREFIX}refund case {case.pk} opened for cancelled event registration {registration} "
                     f"(charge {pk}); staff approve or decline it")
    return lines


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
            follow = "; it was paid too, so a refund case is opened for staff to decide"
        elif place > 1 and unpaid:
            follow = "; its unpaid charge is cancelled"
        lines.append(f"  event {event} ({title}): {username}, {verb} registration {pk} ({status}){follow}")
    return lines
