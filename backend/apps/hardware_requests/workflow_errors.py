class WorkflowRefusal(Exception):
    default_code = None

    def __init__(self, message, code=None, *, replay_code=None):
        super().__init__(message)
        self.code = self.default_code if code is None else code
        self.replay_code = replay_code


class InvalidTransition(WorkflowRefusal):
    default_code = "invalid_transition"


class RequesterBlocked(Exception):
    pass


class RequestValidationError(WorkflowRefusal):
    default_code = "validation_error"


class KitCountError(RequestValidationError):
    """A refused kit-component count; `code` lets a client map it to its own copy."""

    def __init__(self, message, code):
        super().__init__(message, code)


class ReturnValidationError(WorkflowRefusal):
    default_code = "return_validation_error"


class BoxValidationError(Exception):
    """Bad box input (unknown/inactive box code) - maps to 400."""

    def __init__(self, message, *, replay_code=None):
        super().__init__(message)
        self.replay_code = replay_code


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
