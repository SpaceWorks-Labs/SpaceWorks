"""Limits on staff routes that mail on demand (the till receipt and the ticket pay link)."""

from rest_framework.throttling import UserRateThrottle


class MailResendThrottle(UserRateThrottle):
    scope = "mail_resend"
