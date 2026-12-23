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
from django.utils.translation import gettext_lazy  # noqa: E402


class MachineHasLiveWork(APIException):
    """Retirement is refused while a booking, accepted job or running job depends on the machine."""
    status_code = 409
    default_code = "machine_has_live_work"
    default_detail = gettext_lazy("This machine has upcoming bookings or active jobs. Cancel or finish them first.")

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


class ConsumableProductUnavailable(APIException):
    status_code = 400
    default_code = "consumable_product_unavailable"
    default_detail = gettext_lazy("The linked inventory product is unavailable. Use an active quantity-tracked product.")


class ConsumablePoolRetired(APIException):
    status_code = 400
    default_code = "consumable_pool_retired"
    default_detail = gettext_lazy("This consumable pool is retired.")


class TemplateKeyTaken(APIException):
    """A copy never overwrites another template, nor shadows a built-in, that already holds its key."""
    status_code = 409
    default_code = "template_exists"
    default_detail = gettext_lazy("A template with this name already exists. Choose another name.")
