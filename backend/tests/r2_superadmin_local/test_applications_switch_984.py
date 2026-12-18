"""Decision 984: the superadmin console switch for NEW hosting requests (`applications_open`), next to the env closer."""

import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.hosting_requests.availability import applications_open
from apps.managed_hosting.models import PlatformHostingBillingSettings

from .helpers import api, superadmin

pytestmark = pytest.mark.django_db
URL = "/api/v1/admin/platform/hosting-switch"


@pytest.fixture(autouse=True)
def _plain(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    settings.MANAGED_PLANS_ENABLED = None
    settings.HOSTING_APPLICATIONS_OPEN = True
    cache.clear()


def test_default_is_open_and_the_console_can_close_and_reopen_it_with_audit():
    root = superadmin()
    assert applications_open() and api(root).get(URL).json()["applications_open"] is True
    closed = api(root).put(URL, {"applications_open": False}, format="json")
    assert closed.status_code == 200 and closed.json()["applications_open"] is False and not applications_open()
    assert api(root).put(URL, {"applications_open": True}, format="json").json()["applications_open"] is True
    assert applications_open()
    rows = AuditLog.objects.filter(action="managed_hosting.applications_switch_changed").order_by("id")
    assert [(r.meta["from"], r.meta["to"]) for r in rows] == [(True, False), (False, True)]


def test_the_environment_closes_it_for_good_and_the_console_cannot_reopen_it(settings):
    settings.HOSTING_APPLICATIONS_OPEN = False
    root = superadmin()
    body = api(root).get(URL).json()
    assert body["applications_open"] is False and body["applications_forced_by_environment"] is True
    assert api(root).put(URL, {"applications_open": True}, format="json").status_code == 400
    assert not applications_open()


def test_an_empty_body_is_refused_and_enabled_still_works_alone():
    root = superadmin()
    assert api(root).put(URL, {}, format="json").status_code == 400
    assert api(root).put(URL, {"enabled": True}, format="json").json()["enabled"] is True
    assert PlatformHostingBillingSettings.load().applications_open is True


def test_only_a_superadmin_may_change_it():
    assert api().put(URL, {"applications_open": False}, format="json").status_code in (401, 403)
