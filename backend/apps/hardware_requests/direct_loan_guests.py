"""Live guest-pass holders for the desk's direct-loan borrower list (0.12.0, UI lane U1).

`_borrower_for_makerspace` already accepts a person holding a live guest pass; the list must offer
the same people or the desk cannot pick them. Rows mimic a membership for the serializer, with no
membership id, `is_guest_pass` set and the pass end in `pass_valid_until`.
"""
from types import SimpleNamespace

from apps.accounts.staff_identity import person_q
from django.db.models import OuterRef, Subquery
from django.utils import timezone

from apps.makerspaces.guest_pass_invites import known_to_staff
from apps.makerspaces.guest_pass_policy import guest_passes_on
from apps.makerspaces.models import GuestPass
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES
from apps.payments.models import Payment


def guest_pass_rows(makerspace, *, exclude_user_ids=()):
    if not guest_passes_on(makerspace):
        return []
    now = timezone.now()
    # Mirror guest_pass_queries.payment_cleared without querying each day pass.
    day_charge = Payment.objects.filter(
        makerspace=makerspace, subject_type=Payment.SubjectType.GUEST_PASS,
        subject_id=OuterRef("pk"),
    ).order_by("pk").values("status")[:1]
    holders = (known_to_staff(GuestPass.objects).filter(
        person_q("holder__"), makerspace=makerspace, status__in=GuestPass.LIVE_STATUSES,
        holder__is_active=True, holder__access_status="active", valid_from__lte=now, valid_until__gt=now,
    ).exclude(holder_id__in=exclude_user_ids).select_related("holder")
        .annotate(day_payment_status=Subquery(day_charge))
        .order_by("holder__display_name", "holder_id", "-valid_from", "-pk"))
    seen, rows = set(), []
    for row in holders.iterator(chunk_size=200):
        if row.holder_id in seen:
            continue
        if (row.kind == GuestPass.Kind.DAY and row.day_payment_status is not None
                and row.day_payment_status not in PAID_OR_WAIVED_PAYMENT_STATUSES):
            continue
        seen.add(row.holder_id)
        rows.append(SimpleNamespace(id=None, user=row.holder, is_guest_pass=True, pass_valid_until=row.valid_until))
    return rows
