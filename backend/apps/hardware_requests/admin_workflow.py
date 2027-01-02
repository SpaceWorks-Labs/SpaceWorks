from apps.hardware_requests.lending_privacy import LendingRulesNotMet
from apps.hardware_requests.workflow_errors import (
    BoxUnavailable,
    BoxValidationError,
    InvalidTransition,
    RequestValidationError,
    RequesterBlocked,
)
from apps.inventory.availability import InsufficientStock

WORKFLOW_EXCEPTIONS = (
    InvalidTransition,
    RequestValidationError,
    RequesterBlocked,
    LendingRulesNotMet,
    BoxUnavailable,
    BoxValidationError,
    InsufficientStock,
)
