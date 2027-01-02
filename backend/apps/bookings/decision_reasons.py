"""Reasons the app itself writes on a booking, kept as one fixed English value and translated when read.

A reason staff type stays exactly as typed; only a value from ``FIXED_REASONS`` is translated, in the
reader's language (decision 2273, line-web-04b r2 F8). The web keeps the same value in
``frontend/src/features/bookings/bookingReasons.ts``.
"""

from django.utils.translation import gettext, gettext_noop

EVENT_CANCELLED = gettext_noop("The event was cancelled.")
FIXED_REASONS = frozenset({EVENT_CANCELLED})


def reason_text(reason):
    """The reason as the reader should see it: a known fixed value translated, anything else unchanged."""
    return gettext(reason) if reason in FIXED_REASONS else reason
