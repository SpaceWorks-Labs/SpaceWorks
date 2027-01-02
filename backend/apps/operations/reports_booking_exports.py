"""Explicit export projections read PII through Booking's model accessors."""

from django.utils.translation import gettext
import json

from apps.accounts import rbac
from apps.bookings.answer_disclosure import listed_answers
from apps.bookings.models import Booking
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from rest_framework.exceptions import ValidationError
from .report_definitions_bookings import ANSWER_FIELDS, RESERVATION_FIELDS
from .report_types import ReportResult


def _reservations(makerspace_id, subject_kind, subject_id, date_range, limit, actor):
    if makerspace_id is None or subject_kind != "bookable_space" or subject_id is None:
        raise ValidationError(gettext("Reservation exports require a tenant-local bookable_space subject."))
    # Load the encryption tenant path in one query; values()/raw __dict__ bypass
    # ScopedPiiModelMixin and could export ciphertext or cause a query per row.
    rows = Booking.objects.filter(space__makerspace_id=makerspace_id, space_id=subject_id).select_related("space")
    start, end = date_range or (None, None)
    if start is not None:
        rows = rows.filter(ends_at__gt=start)
    if end is not None:
        rows = rows.filter(starts_at__lt=end)
    if actor is not None:  # decision 2219: a unit-limited reader's file holds their unit's members only
        rows = narrow_user_queryset(rows, actor, makerspace_id, "member_id", rbac.Action.MANAGE_BOOKINGS)
    rows = rows.order_by("starts_at", "pk")
    return rows if limit is None else rows[:limit]


def build_reservations(makerspace_id, *, subject_kind, subject_id, limit=None, date_range=None, actor=None):
    rows = list(_reservations(makerspace_id, subject_kind, subject_id, date_range, limit, actor))
    from apps.bookings.organization_booking import organization_names
    organizations = organization_names(row.pk for row in rows)
    return ReportResult(RESERVATION_FIELDS, [{
        "organization": organizations.get(row.pk, ""), "booking_id": row.pk, "space_id": row.space_id, "space_name": row.space.name,
        "name": row.name, "email": row.email, "phone": row.phone,
        "starts_at": row.starts_at, "ends_at": row.ends_at, "status": row.status, "created_at": row.created_at,
    } for row in rows])


def build_answers(makerspace_id, *, subject_kind, subject_id, limit=None, date_range=None, actor=None):
    rows = _reservations(makerspace_id, subject_kind, subject_id, date_range, limit, actor)
    return ReportResult(ANSWER_FIELDS, [{
        "booking_id": row.pk, "space_id": row.space_id, "starts_at": row.starts_at,
        "ends_at": row.ends_at, "status": row.status,
        # Preserve the stored answer/schema snapshot; a later form edit does not
        # relabel historical answers. No token, note or payment fields are read.
        # A private answer is named, never quoted (decision 2329).
        "answers": json.dumps(listed_answers(row), ensure_ascii=False),
    } for row in rows])
