class InvalidTransition(Exception):
    pass


class RequesterBlocked(Exception):
    pass


class RequestValidationError(Exception):
    pass


class KitCountError(RequestValidationError):
    """A refused kit-component count; `code` lets a client map it to its own copy."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


class ReturnValidationError(Exception):
    pass


class BoxValidationError(Exception):
    """Bad box input (unknown/inactive box code) - maps to 400."""


class BoxUnavailable(Exception):
    """Box is already out on another active loan - maps to 409."""


class EvidenceNotUploaded(Exception):
    pass


class DepositRequired(Exception):
    """A blocking loan deposit is still unpaid - maps to 409, before evidence checks."""

    def __init__(self, payment):
        self.payment = payment
        super().__init__(
            f"Loan deposit #{payment.pk} must be settled before this request can be issued."
        )
