"""FLOW-PLATFORM: the platform's /control/ pages are superadmin-only, for read AND write (decision 1123).

Every page below is the /control/ twin of an API route whose states are proven elsewhere (the control-parity map in
`config/control_parity_entries*.py` names the twin); what this file proves is the gate they all share: anonymous
and non-superuser callers never get the page and a POST from them changes nothing.
"""
import uuid

import pytest
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_control_makerspace_admin import control_client

pytestmark = pytest.mark.django_db
ZERO = uuid.UUID(int=0)


# Pages that answer 403 even to the superuser in this fixture, each for a stated reason.
REFUSES_SUPERUSER_WITHOUT_PROOF = {
    "admin:backup_backuparchive_notice": "a made-up notice token is refused",
    "admin:hosting_requests_hostingrequest_create_makerspace": "needs a recent re-authentication and an accepted row",
}
# Pages addressed by the all-zero id, which resolves to nothing: 404 for the superuser.
UNKNOWN_ID_PAGES = {"admin:makerspaces_makerspace_space_restore", "admin:tenant_migration_selfhostmoverequest_run"}


def _pages(lab):
    return [
        ("admin:backup_backuparchive_notice", ["x"]),
        ("admin:backup_backupkeyfingerprint_keys", []),
        ("admin:backup_platformbackupsettings_console", []),
        ("admin:makerspaces_makerspace_backup", [lab.pk]),
        ("admin:makerspaces_makerspace_space_restore", [lab.pk, ZERO]),
        ("admin:makerspaces_makerspace_keys", [lab.pk]),
        ("admin:hosting_requests_hostingrequest_create_makerspace", [1]),
        ("admin:tenant_migration_selfhostmoverequest_run", [ZERO]),
        ("admin:managed_hosting_spacehostingtype_limits", []),
        ("control-rls", []),
    ]


def _audited():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


def _never_the_page(response, url, expected):
    """Anonymous: 302 to the /control/ login. Logged-in non-superuser: 403 (the gate, not a login bounce)."""
    assert response.status_code == expected, (url, response.status_code)
    if expected == 302:
        assert response["Location"] == f"/control/login/?next={url}", url


def test_anonymous_callers_never_reach_a_platform_control_page():
    lab = Makerspace.objects.create(name="Gate Lab", slug="gate-lab")
    before = _audited()
    for name, args in _pages(lab):
        url = reverse(name, args=args)
        client = Client(HTTP_HOST="localhost")
        _never_the_page(client.get(url), url, 302)
        _never_the_page(client.post(url, {"action": "x"}), url, 302)
    assert _audited() == before


@pytest.mark.parametrize("who", ["member", "space_manager"])
def test_a_non_superuser_never_reaches_a_platform_control_page_and_a_post_changes_nothing(who):
    lab = Makerspace.objects.create(name="Gate Lab Two", slug=f"gate-lab-{who}".replace("_", "-"))
    user = (User.objects.create_user(username=f"gate-{who}") if who == "member"
            else staff_account(lab, "gate-manager", "space_manager"))
    before = _audited()
    for name, args in _pages(lab):
        url = reverse(name, args=args)
        for verb in ("get", "post"):  # a fresh login per request: a refused session is ended, so reuse hides pages
            client = Client(HTTP_HOST="localhost")
            client.force_login(user)
            response = client.get(url) if verb == "get" else client.post(
                url, {"action": "rotate_dek", "confirm_slug": lab.slug})
            _never_the_page(response, url, 403)
    assert _audited() == before


def test_the_superuser_is_not_refused_on_the_platform_control_pages():
    lab = Makerspace.objects.create(name="Gate Lab Three", slug="gate-lab-three")
    client = control_client()
    for name, args in _pages(lab):
        status = client.get(reverse(name, args=args)).status_code
        if name in REFUSES_SUPERUSER_WITHOUT_PROOF:
            assert status == 403, name
        elif name in UNKNOWN_ID_PAGES:
            assert status == 404, name  # the zero id resolves to nothing
        else:
            assert status == 200, name
