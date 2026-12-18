"""Account-owned operational choices; mandatory security is deliberately absent."""
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

OPTIONAL = ("organization.authority_granted", "organization.authority_summary", "accounts.platform_authority_granted")
from apps.integrations.notification_catalog import PLATFORM_OPERATOR_EVENTS
OPERATOR = tuple(PLATFORM_OPERATOR_EVENTS)


def validate(value):
    if not isinstance(value, dict) or set(value) - set(OPTIONAL + OPERATOR) or any(type(v) is not bool for v in value.values()):
        raise ValidationError(gettext("Choose only optional authority notice events with boolean values."))
    return value


def enabled(user, event):
    return event in OPTIONAL + OPERATOR and user.optional_notice_events.get(event, True) is True


def cells(user):
    keys = OPTIONAL + (OPERATOR if user.is_superuser or user.role == "superadmin" else ())
    return [{"key": key, "enabled": enabled(user, key), "mandatory": False, "reason": ""} for key in keys]
