from django.utils.translation import gettext_lazy
from rest_framework.exceptions import APIException


class EventInvalidTransition(Exception):
    pass


class CapacityConflict(Exception):
    pass


class UseSeriesCollaborators(Exception):
    pass


class RegistrationClosed(Exception):
    pass


class RegistrationRejected(Exception):
    pass


class FeedbackIneligible(Exception):
    """Uniform public failure for every certificate eligibility mismatch."""


class FeedbackConflict(Exception):
    pass


class DuplicateRegistration(Exception):
    def __init__(self, *args, fresh_status=None):
        super().__init__(*args)
        self.fresh_status = fresh_status


class DuplicateCheckInOperation(Exception):
    pass


class CheckInLeaseExpired(APIException):
    status_code = 410
    default_detail = "The check-in lease synchronization deadline passed."
    default_code = "checkin_lease_expired"


class CheckInLeaseWindowChanged(APIException):
    status_code = 409
    default_detail = gettext_lazy("The event check-in window changed. Download a new roster.")
    default_code = "checkin_lease_window_changed"
