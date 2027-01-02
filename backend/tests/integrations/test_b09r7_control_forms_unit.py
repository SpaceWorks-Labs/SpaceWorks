"""backend-B09-r7 F2: the /control/ forms ask for the window as the API does, and a new field is noticed."""

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django import forms
from django.contrib import admin
from django.test import RequestFactory

from apps.accounts import pii_presentation
from apps.apiclients.admin_clients import ApiClientAdmin
from apps.apiclients.scope_registry_reads import PARTICIPANT_READ
from apps.integrations.admin_destinations import NotificationDestinationAdmin
from apps.integrations.outbound_names_admin import NamesWindowAdminMixin
from config.admin_access import SuperuserOnlyModelAdmin

SPACE = SimpleNamespace(pk=4, smtp_host="mail.old", telegram_group_chat_id="1", smtp_port=587, smtp_username="",
                        email_provider="")


@pytest.fixture
def shut():
    with patch.object(pii_presentation, "is_platform_superadmin", return_value=True), \
            patch.object(pii_presentation, "_scopes", return_value=(frozenset(), frozenset())):
        yield


def _ask(model_admin, form, cleaned):
    """Run the real check inside a real form's clean, as get_form wraps it."""
    class Base:
        def get_form(self, request, obj=None, **kwargs):
            class Plain(forms.Form):
                def clean(self):
                    return cleaned

            return Plain

    class Host(NamesWindowAdminMixin, Base):
        def ask_names_window(self, user, _wrapped, values):
            model_admin.ask_names_window(None, user, form, values)

    guarded = Host().get_form(SimpleNamespace(user=object()))(data={})
    return guarded.is_valid()


def test_a_room_or_webhook_with_names_needs_the_window(shut):
    form = SimpleNamespace(instance=SimpleNamespace(payload_version=1))
    room = {"makerspace": SPACE, "is_active": True, "channel": "webhook"}
    assert not _ask(NotificationDestinationAdmin, form, room)
    assert _ask(NotificationDestinationAdmin, form, {**room, "is_active": False})  # switching off stays open
    assert _ask(NotificationDestinationAdmin, form, {**room, "payload_version": 2})  # no names in version 2


@pytest.mark.parametrize("changes,changed,scopes,allowed", [
    ({"smtp_host": "mail.elsewhere"}, [], [], False),
    ({"telegram_bot_token": "secret"}, [], [], False),
    ({"smtp_host": "mail.old"}, [], [], True),
    ({}, ["is_active"], [PARTICIPANT_READ], False),
    ({}, ["label"], [PARTICIPANT_READ], True),
])
def test_the_api_client_form_needs_the_window_where_the_api_does(shut, changes, changed, scopes, allowed):
    form = SimpleNamespace(integration_changes=lambda _: changes, changed_data=changed,
                           instance=SimpleNamespace(pk=9, scopes=scopes))
    assert _ask(ApiClientAdmin, form, {"makerspace": SPACE, "is_active": True}) is allowed


#: Every editable /control/ field that names a recipient, an address or a secret, and what guards it.
#: A new one fails the test below until it is decided here.
def _rows(decision, model, fields):
    return {f"{model}.{name}": decision for name in fields.split()}


WINDOW = "asks for the personal-data window"
TOLD = "no window: the spaces it serves are told (decision 2355)"
DECIDED = {
    **_rows(WINDOW, "integrations.NotificationDestination", "new_webhook_url telegram_chat_id"),
    **_rows(WINDOW, "apiclients.ApiClient", "smtp_host smtp_port smtp_username smtp_password telegram_bot_token "
                                            "telegram_group_chat_id"),
    **_rows("no window: how or as whom the space's mail is sent, not where", "apiclients.ApiClient",
            "smtp_from_email smtp_use_tls smtp_use_ssl"),
    **_rows("no window: the form accepts only members of that space", "integrations.NotificationRecipient", "user"),
    **_rows(TOLD, "integrations.PlatformEmailSettings", "email_provider from_email provider_credentials smtp_host "
                                                        "smtp_port smtp_use_ssl smtp_use_tls smtp_username"),
    **_rows(TOLD, "integrations.PlatformPushSettings", "apns_private_key_raw clear_apns_credentials "
                                                       "clear_fcm_credentials"),
    **_rows(TOLD, "integrations.PlatformSmsSettings", "auth_token_raw clear_auth_token"),
    **_rows(TOLD, "integrations.PlatformWhatsAppSettings", "access_token_raw app_secret_raw clear_access_token "
                                                           "clear_app_secret phone_number_id"),
    **_rows("no window: how people sign in; no space's names are sent", "accounts.OidcProvider",
            "clear_client_secret client_secret_raw firebase_api_key firebase_auth_domain hosted_project jwks_url"),
    **_rows("no window: how people sign in", "accounts.PlatformAttestationSettings", "clear_play_integrity_credentials"),
    **_rows("no window: how people sign in", "accounts.PlatformLoginMethods", "password_enabled phone_enabled"),
    **_rows("no window: how people sign in", "accounts.PlatformSocialAuthSettings",
            "apple_private_key_raw clear_github_client_secret github_client_secret_raw"),
    **_rows("no window: an account's own password", "accounts.User", "password1 password2 usable_password"),
    **_rows("no window: an app's token meets its owner's window", "oauth2_provider.Application",
            "client_secret hash_client_secret user"),
    **_rows("no window: owner decision #111 Q2 (backups)", "backup.BackupDestination",
            "endpoint_url new_secret_access_key"),
    **_rows("no window: read from the camera, nothing is sent", "machines.Machine", "camera_feed_url"),
    **_rows("no window: the address the space's pages are served on", "makerspaces.Makerspace",
            "frontend_domain hosting_request"),
    **_rows("no window: the organisation's own contact addresses", "organizations.Organization",
            "billing_email contact_email"),
    **_rows("no window: a grant of authority, not a recipient", "organizations.OrganizationMembership", "user"),
    **_rows("no window: a payment rail; open question for the owner", "payments.MakerspacePaymentSettings",
            "stripe_secret_key stripe_webhook_secret"),
    **_rows("no window: a payment rail; open question for the owner", "payments.PlatformStripeConnectSettings",
            "stripe_secret_key stripe_webhook_secret"),
}

WORDS = re.compile(r"webhook|smtp|chat_id|secret|token|password|recipient|email|_url$|api_key|credential|"
                   r"destination|reply_to|private_key|host|domain|phone|sender|^user$")


class _Operator:
    is_active = is_staff = is_superuser = is_authenticated = True
    pk = id = 1
    role = "superadmin"

    def has_perm(self, *args, **kwargs):
        return True

    has_module_perms = has_perm


def _editable_recipient_fields():
    request = RequestFactory().get("/")
    request.user, request.session = _Operator(), {}
    found, unread = set(), set()
    for model, model_admin in admin.site._registry.items():
        label = model._meta.label
        try:
            writable = model_admin.has_add_permission(request) or model_admin.has_change_permission(request)
        except Exception:  # a singleton counts its rows: treat it as writable
            writable = True
        if not writable:
            continue
        try:
            read_only = set(model_admin.get_readonly_fields(request, None))
            form = model_admin.get_form(request, None)
            names = [name for name in form.base_fields if name not in read_only]
        except Exception:
            unread.add(label)
            continue
        found |= {f"{label}.{name}" for name in names if WORDS.search(name)}
    return found, unread


def test_every_editable_recipient_address_or_secret_field_is_decided():
    with patch.object(SuperuserOnlyModelAdmin, "_has_superuser_access", return_value=True):
        found, unread = _editable_recipient_fields()
    assert (found - set(DECIDED), set(DECIDED) - found, unread) == (set(), set(), set()), "\n".join(
        ["", *sorted(found), "UNREAD:", *sorted(unread), "STALE:", *sorted(set(DECIDED) - found)])


#: Actions that send, issue or reset, and admin files with their own pages. None sets a recipient chosen on the
#: page; a new one has to be looked at and added here.
ACTIONS = {
    "approve_and_issue",  # legacy scope only: no names
    "requeue_failed_deliveries", "retry_selected",  # the recipient already stored
    "resend_links_selected", "reset_password_selected", "reset_two_step",  # the person's own address
    "test_destinations",  # a backup destination test object
}
OWN_PAGES = {
    "accounts/admin_native_apps.py", "accounts/admin_pii_access.py", "backup/admin.py", "backup/admin_deployment.py",
    "backup/admin_keys.py", "backup/admin_space_backup.py", "encryption/admin_keys.py",
    "hardware_requests/admin_request_review.py", "hosting_requests/admin.py", "inventory/admin.py",
    "makerspaces/admin_capability_purge.py", "makerspaces/admin_security.py", "makerspaces/admin_staff_accounts.py",
    "managed_hosting/admin_limits.py", "operations/admin.py", "tenant_migration/admin_selfhost_move.py",
}


def test_every_sending_action_and_own_admin_page_is_known():
    apps_dir = Path(__file__).resolve().parents[2] / "apps"
    actions, pages = set(), set()
    for path in apps_dir.glob("*/admin*.py"):
        source = path.read_text(encoding="utf-8")
        if "def get_urls" in source:
            pages.add(path.relative_to(apps_dir).as_posix())
        for name in re.findall(r"@admin\.action\([^\n]*\)\s+def (\w+)", source):
            if re.search(r"send|retry|requeue|issue|secret|token|rotate|webhook|recipient|invite|reset|test|mail", name):
                actions.add(name)
    assert (actions, pages) == (ACTIONS, OWN_PAGES)
