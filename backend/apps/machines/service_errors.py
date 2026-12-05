"""Typed failures for the machine-service workflow."""


class ServiceInvalidTransition(Exception):
    pass


class ServiceMachineUnavailable(Exception):
    pass


class ServiceInsufficientStock(Exception):
    pass


class ServiceConsumptionInvalid(Exception):
    pass


from rest_framework.exceptions import APIException  # noqa: E402


class MachineHasLiveWork(APIException):
    """Flow audit (decision 1124): retiring a machine is refused while bookings or accepted jobs depend on it."""
    status_code = 409
    default_code = "machine_has_live_work"
    default_detail = "This machine has upcoming bookings or accepted jobs. Cancel or finish them first."

    def __init__(self, booking_ids, request_ids):
        self.detail = {"detail": self.default_detail, "code": self.default_code,
                       "booking_ids": list(booking_ids), "service_request_ids": list(request_ids)}


class MachineRetired(APIException):
    """Flow audit (decision 1131): a retired machine takes no edits; unretire it first."""
    status_code = 409
    default_code = "machine_retired"
    default_detail = "This machine is retired. Reactivate it before editing."

    def __init__(self):
        self.detail = {"detail": self.default_detail, "code": self.default_code}
