"""Unusual-login check routes (lane S-B), mounted under ``/api/v1/auth/`` by ``urls_security``."""

from django.urls import path

from apps.accounts.views_devices import KnownDeviceDetailView, KnownDeviceListView
from apps.accounts.views_email_change import EmailChangeConfirmView, EmailChangeView
from apps.accounts.views_login_codes import LoginCodeResendView
from apps.accounts.views_walk_in_contact import WalkInContactConfirmView
from apps.accounts.views_security_alerts import SecurityAlertNotMeView, SecurityAlertSignInView

urlpatterns = [
    path("login-code/resend", LoginCodeResendView.as_view(), name="auth-login-code-resend"),
    path("devices", KnownDeviceListView.as_view(), name="auth-devices"),
    path("devices/<int:device_id>", KnownDeviceDetailView.as_view(), name="auth-device-detail"),
    path("email-change", EmailChangeView.as_view(), name="auth-email-change"),
    path("email-change/confirm", EmailChangeConfirmView.as_view(), name="auth-email-change-confirm"),
    path("security-alerts/not-me", SecurityAlertNotMeView.as_view(), name="auth-security-alerts-not-me"),
    path("security-alerts/sign-in", SecurityAlertSignInView.as_view(), name="auth-security-alerts-sign-in"),
    path("walk-in-contact/confirm", WalkInContactConfirmView.as_view(), name="auth-walk-in-contact-confirm"),
]
