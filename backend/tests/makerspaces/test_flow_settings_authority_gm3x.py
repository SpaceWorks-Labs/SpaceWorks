"""GAP-MEMBER3B (1150, 1169): grants and locks over HTTP with exact audit counts and exact refusals.

Both routes are Space Manager only. Grants replace one module's live set (rows are append-only: revoke ends the row,
the next grant is a new one); a repeated identical PUT changes nothing and writes no audit row. A lock is idempotent the
same way. A refused caller changes nothing and writes nothing.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models_settings_authority import ModuleSettingLock, ModuleSettingsGrant
from apps.makerspaces.module_install import install_module
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _grants(space):
    return reverse("admin-settings-authority-grants", args=[space.pk])


def _locks(space):
    return reverse("admin-settings-authority-locks", args=[space.pk])


def _world(slug):
    space = make_space(slug)
    install_module(space, "events")
    return (space, staff_account(space, f"{slug}-sm", "space_manager"), staff_account(space, f"{slug}-em", "event_manager"),
            staff_account(space, f"{slug}-bm", "booking_manager"))


def _live(space):
    return ModuleSettingsGrant.objects.filter(makerspace=space, revoked_at__isnull=True)


def test_grants_are_created_revoked_and_repeated_with_one_audit_row_per_change():
    space, manager, events, _ = _world("gm3x-grants")
    sm = authenticated_client(manager)
    body = {"module": "events", "grantee_ids": [events.pk]}
    first = sm.put(_grants(space), body, format="json")
    assert first.status_code == 200, first.data
    assert list(_live(space).values_list("grantee_id", flat=True)) == [events.pk]
    again = sm.put(_grants(space), body, format="json")
    assert again.status_code == 200 and _live(space).count() == 1
    assert AuditLog.objects.filter(action="settings.grant_created", makerspace=space).count() == 1
    emptied = sm.put(_grants(space), {"module": "events", "grantee_ids": []}, format="json")
    assert emptied.status_code == 200 and _live(space).count() == 0
    assert AuditLog.objects.filter(action="settings.grant_revoked", makerspace=space).count() == 1
    sm.put(_grants(space), {"module": "events", "grantee_ids": []}, format="json")
    assert AuditLog.objects.filter(action="settings.grant_revoked", makerspace=space).count() == 1
    sm.put(_grants(space), body, format="json")
    assert ModuleSettingsGrant.objects.filter(makerspace=space).count() == 2  # append-only: the old row is kept, revoked


def test_a_grant_to_an_ineligible_person_an_unknown_module_or_a_bad_body_is_400_and_changes_nothing():
    space, manager, events, booking = _world("gm3x-grants-bad")
    sm = authenticated_client(manager)
    for body in ({"module": "events", "grantee_ids": [booking.pk]}, {"module": "events", "grantee_ids": [manager.pk]},
                 {"module": "no-such-module", "grantee_ids": []}, {"grantee_ids": []}, {"module": "events"}):
        response = sm.put(_grants(space), body, format="json")
        assert response.status_code == 400, (body, response.data)
    assert not ModuleSettingsGrant.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(action__startswith="settings.grant").exists()


def test_locks_are_created_once_released_once_and_a_security_key_is_refused_400():
    space, manager, _, _ = _world("gm3x-locks")
    sm = authenticated_client(manager)
    body = {"setting_key": "event_reminder_lead_hours", "locked": True, "note": "Fixed"}
    assert sm.put(_locks(space), body, format="json").status_code == 200
    assert sm.put(_locks(space), body, format="json").status_code == 200
    assert ModuleSettingLock.objects.filter(makerspace=space, released_at__isnull=True).count() == 1
    assert AuditLog.objects.filter(action="settings.lock_created", makerspace=space).count() == 1
    release = {"setting_key": "event_reminder_lead_hours", "locked": False}
    assert sm.put(_locks(space), release, format="json").data == []
    assert sm.put(_locks(space), release, format="json").data == []
    assert AuditLog.objects.filter(action="settings.lock_released", makerspace=space).count() == 1
    refused = sm.put(_locks(space), {"setting_key": "security.passkeys_allowed", "locked": True}, format="json")
    assert refused.status_code == 400
    assert not ModuleSettingLock.objects.filter(makerspace=space, released_at__isnull=True).exists()


def test_a_module_manager_a_stranger_and_anonymous_are_refused_before_the_body_and_nothing_is_written():
    space, manager, events, _ = _world("gm3x-grants-auth")
    other, other_manager, _, _ = _world("gm3x-grants-auth-b")
    junk = {"module": "no-such-module"}
    em = authenticated_client(events).put(_grants(space), junk, format="json")
    assert (em.status_code, em.data["code"]) == (403, "permission_denied")
    em_lock = authenticated_client(events).put(_locks(space), {}, format="json")
    assert (em_lock.status_code, em_lock.data["code"]) == (403, "permission_denied")
    foreign, ghost = (authenticated_client(other_manager).put(_grants(space), junk, format="json"),
                      authenticated_client(other_manager).put(_grants(type("S", (), {"pk": 10**9})()), junk, format="json"))
    assert foreign.status_code == ghost.status_code == 404 and foreign.data == ghost.data
    assert APIClient(HTTP_HOST="localhost").put(_grants(space), junk, format="json").status_code == 401
    assert not ModuleSettingsGrant.objects.exists() and not ModuleSettingLock.objects.exists()
