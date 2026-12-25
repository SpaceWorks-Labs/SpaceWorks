from django.utils.translation import gettext
from rest_framework.exceptions import APIException


class BookingConflict(Exception):
    pass


class BookingInvalidTransition(Exception):
    """A booking action the booking's state refuses. Answers 409; ``code`` is the typed reason the UI words."""
    code = "invalid_transition"

    def __init__(self, message="", code=None):
        super().__init__(message)
        if code:
            self.code = code


class MachineUnderRepair(BookingConflict, APIException):
    """A new booking on a machine that is out of service for repair (#93, trace gap 19).

    Still a `BookingConflict`, so callers that collect conflicts (weekly recurrence) keep doing so;
    as an APIException it answers 409 with its own `machine_under_repair` code.
    """
    status_code = 409
    default_code = 'machine_under_repair'
    default_detail = 'This machine is out of service for repair at that time.'

    def __init__(self):
        APIException.__init__(self, {'detail': self.default_detail, 'code': self.default_code}, self.default_code)

    def __str__(self):
        return self.default_detail


class BookerNamesRequiresAvailability(APIException):
    status_code = 400
    default_code = 'booker_names_requires_availability'
    default_detail = 'Booker names require public availability to be enabled.'

    def __init__(self):
        self.detail = {
            'detail': self.default_detail,
            'code': self.default_code,
        }


class SpaceHasLiveBookings(APIException):
    """Flow audit (decision 1124): a space with pending/confirmed future bookings cannot be deactivated
    or re-pointed at another machine; the response names the blocking bookings."""
    status_code = 409
    default_code = 'space_has_live_bookings'
    default_detail = 'This space has upcoming bookings. Cancel or finish them first.'

    def __init__(self, booking_ids, total):
        self.detail = {'detail': self.default_detail, 'code': self.default_code,
                       'booking_ids': list(booking_ids), 'count': total}


class SpaceStale(APIException):
    """The room was changed after the sender read it (screens-04-r3)."""
    status_code = 409
    default_code = 'stale_version'

    def __init__(self):
        super().__init__({'code': 'stale_version', 'detail': gettext(
            'Someone changed this space while you were editing. Check the latest values, then save again.')}, 'stale_version')


class OrganizationHoursConflict(APIException):
    """Decision 1136: an allowance edit that would strand held hours or orphan grants is a typed 409."""
    status_code = 409
    default_code = 'organization_hours_conflict'

    def __init__(self, code, detail, **extra):
        self.detail = {'detail': detail, 'code': code, **extra}
