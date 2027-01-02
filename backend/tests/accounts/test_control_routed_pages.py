"""Every hand-written page routed under /control/: who may open it, and that a change needs a POST with CSRF.

A new page is red until it is declared here, and a declared page must really be shut to everyone else.
"""
import uuid

import pytest
from django.contrib import admin
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.audit.models import AuditLog
from tests.accounts.account_factories import make_staff
from tests.accounts.mfa_helpers import enrolled, force_mfa_login
from tests.r2_superadmin_local.helpers import space, superadmin

ONE, UID = (1,), (uuid.UUID(int=1),)
# name -> the arguments its address takes
PAGES = {
    "admin:accounts_nativeappregistration_mobile_readiness": (),
    "admin:accounts_user_pii_reveal": ONE,
    "admin:auth_user_password_change": ONE,
    "admin:password_change": (),
    "admin:backup_backuparchive_notice": ("token",),
    "admin:backup_backupkeyfingerprint_keys": (),
    "admin:backup_platformbackupsettings_console": (),
    "admin:hardware_requests_hardwarerequest_review": ONE,
    "admin:hosting_requests_hostingrequest_create_makerspace": ONE,
    "admin:inventory_inventoryproduct_bulk_import": (),
    "admin:makerspaces_makerspace_backup": ONE,
    "admin:makerspaces_makerspace_capability_purge": ONE,
    "admin:makerspaces_makerspace_create_staff_account": ONE,
    "admin:makerspaces_makerspace_keys": ONE,
    "admin:makerspaces_makerspace_security": ONE,
    "admin:makerspaces_makerspace_space_restore": (1, uuid.UUID(int=1)),
    "admin:managed_hosting_spacehostingtype_limits": (),
    "admin:operations_stocktakesession_count": ONE,
    "admin:operations_stocktransfer_add": (),
    "admin:tenant_migration_selfhostmoverequest_run": UID,
    "control-rls": (),
    "control-storage": (),
}
# Django's own pages of a model; ours override some of these and are covered by the admin gate's tests.
USUAL = ("changelist", "add", "delete", "change", "history", "autocomplete")


def _routes(patterns=None, prefix="", namespace=""):
    for pattern in get_resolver().url_patterns if patterns is None else patterns:
        if isinstance(pattern, URLResolver):
            inner = f"{pattern.namespace}:" if pattern.namespace else ""
            yield from _routes(pattern.url_patterns, prefix + str(pattern.pattern), namespace + inner)
        elif isinstance(pattern, URLPattern) and prefix.startswith("control/") or (
                isinstance(pattern, URLPattern) and str(pattern.pattern).startswith("control/")):
            view = getattr(pattern.callback, "__wrapped__", pattern.callback)
            while hasattr(view, "__wrapped__"):
                view = view.__wrapped__
            view = getattr(view, "__func__", view)
            if view.__module__.startswith(("apps.", "config.")):
                # A route without a name cannot be declared below, so it is reported under its address.
                yield namespace + pattern.name if pattern.name else f"unnamed route {prefix}{pattern.pattern}"


def _usual():
    return {f"admin:{model._meta.app_label}_{model._meta.model_name}_{name}"
            for model in admin.site._registry for name in USUAL}


def test_every_hand_written_control_page_is_declared():
    admin.autodiscover()
    assert set(_routes()) - _usual() == set(PAGES) - _usual(), "Check who may open the page and what it changes, then list it."


def _url(name):
    return reverse(name, args=PAGES[name])


def _client(**options):
    return Client(HTTP_HOST="localhost", **options)


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(PAGES))
def test_only_a_superadmin_past_the_second_factor_reaches_the_page(name):
    url = _url(name)
    anonymous = _client().get(url)
    assert anonymous.status_code == 302 and "/login" in anonymous["Location"]

    staff = _client()
    staff.force_login(make_staff(space("pages-lab"), username="pages-staff", email="pages-staff@example.test"))
    assert staff.get(url).status_code in {302, 403}

    # A superadmin who has a second factor and has not given it for this session.
    unverified, root = _client(), superadmin("pages-root")
    enrolled(root)
    unverified.force_login(root)
    response = unverified.get(url)
    assert response.status_code == 302 and response["Location"].startswith("/mfa/control/")
    assert not AuditLog.objects.filter(action__startswith="selfhost_move.").exists()


@pytest.mark.django_db
@pytest.mark.parametrize("name", sorted(PAGES))
def test_a_post_without_the_csrf_token_is_refused(name):
    client = _client(enforce_csrf_checks=True)
    force_mfa_login(client, superadmin("pages-csrf"))
    assert client.post(_url(name)).status_code == 403
