"""GAP-MACH3 (decisions 1150/1169): the live and closed states of the presence routes.

An ended or expired presence session, a re-opened one, and a presence module that is switched off are the closed
states. Each test asserts the exact status and typed code of a refusal, or the exact new row for an allowed repeat.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.presence.models import PresencePreference, PresenceSession, PresenceSettings
from apps.presence.models_anthias import SpaceNowConfig
from tests.fixed_roles.helpers import staff_account
from tests.presence.fence_helpers import INSIDE
from tests.presence.test_http_flow_conditions_mod3 import _api, _member, _space, _url
from tests.presence.test_presence_m3 import member as _roster_member
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db(transaction=True)
BODY = {"duration_minutes": 60, **INSIDE}


def _audits(space, action):
    return AuditLog.objects.filter(makerspace=space, action=action).count()


def _started(slug):
    space = _space(slug)
    user = _member(space, f"{slug}-user")
    api = _api(user)
    assert api.post(_url(space), BODY, format="json").status_code == 201
    return space, user, api, PresenceSession.objects.get(account=user, makerspace=space)


def _lapse(row, *, minutes_ago):
    now = timezone.now()
    PresenceSession.objects.filter(pk=row.pk).update(
        started_at=now - timedelta(hours=2), expires_at=now - timedelta(minutes=minutes_ago))
    row.refresh_from_db()


# --- presence-start ------------------------------------------------------------------------------------------
def test_start_after_the_session_was_ended_opens_a_new_one_and_keeps_the_ended_row():
    space, user, api, first = _started("gmach3-ps-ended")
    assert api.post(_url(space, "/current/end")).status_code == 200
    assert api.post(_url(space), BODY, format="json").status_code == 201
    rows = list(PresenceSession.objects.filter(account=user, makerspace=space).order_by("pk"))
    assert [r.pk for r in rows][0] == first.pk and len(rows) == 2
    assert (rows[0].end_reason, rows[0].ended_at is not None) == ("user_ended", True)
    assert rows[1].ended_at is None
    assert _audits(space, "presence.started") == 2


def test_start_after_the_session_expired_closes_it_as_expired_and_opens_a_new_one():
    space, user, api, first = _started("gmach3-ps-expired")
    _lapse(first, minutes_ago=1)
    assert api.post(_url(space), BODY, format="json").status_code == 201
    first.refresh_from_db()
    assert (first.end_reason, first.ended_at) == ("expired", first.expires_at)
    assert PresenceSession.objects.filter(account=user, makerspace=space, ended_at__isnull=True).count() == 1


# --- presence-end --------------------------------------------------------------------------------------------
def test_end_twice_is_an_idempotent_200_with_one_audit_and_the_ended_row_untouched():
    space, user, api, row = _started("gmach3-pe-twice")
    assert api.post(_url(space, "/current/end")).status_code == 200
    row.refresh_from_db()
    ended_at = row.ended_at
    again = api.post(_url(space, "/current/end"))
    assert again.status_code == 200 and again.data["active"] is False and again.data["session"] is None
    row.refresh_from_db()
    assert (row.ended_at, row.end_reason) == (ended_at, "user_ended")
    assert _audits(space, "presence.ended") == 1


def test_end_closes_a_lapsed_session_that_was_never_ended_as_user_ended():
    space, user, api, row = _started("gmach3-pe-lapsed")
    _lapse(row, minutes_ago=30)
    assert api.post(_url(space, "/current/end")).status_code == 200
    row.refresh_from_db()
    assert row.end_reason == "user_ended" and row.ended_at is not None and row.ended_by_id == user.pk


# --- presence-renew ------------------------------------------------------------------------------------------
def _renew(api, space):
    return api.post(_url(space, "/current/renew"), {"duration_minutes": 60}, format="json")


def test_renew_without_any_session_is_the_typed_400_session_required():
    space = _space("gmach3-pr-none")
    api = _api(_member(space, "gmach3-pr-none-user"))
    response = _renew(api, space)
    assert response.status_code == 400 and response.data["code"] == "session_required"
    assert _audits(space, "presence.renewed") == 0


def test_renew_after_the_session_was_ended_is_the_typed_400_session_ended_and_changes_nothing():
    space, user, api, row = _started("gmach3-pr-ended")
    api.post(_url(space, "/current/end"))
    row.refresh_from_db()
    response = _renew(api, space)
    assert response.status_code == 400 and response.data["code"] == "session_ended"
    after = PresenceSession.objects.get(pk=row.pk)
    assert (after.ended_at, after.revision, after.expires_at) == (row.ended_at, row.revision, row.expires_at)
    assert _audits(space, "presence.renewed") == 0


def test_renew_ten_minutes_past_expiry_is_the_typed_400_session_expired():
    space, user, api, row = _started("gmach3-pr-late")
    _lapse(row, minutes_ago=11)
    response = _renew(api, space)
    assert response.status_code == 400 and response.data["code"] == "session_expired"
    assert PresenceSession.objects.get(pk=row.pk).revision == row.revision
    assert _audits(space, "presence.renewed") == 0


def test_renew_inside_the_grace_window_reopens_the_expired_session():
    space, user, api, row = _started("gmach3-pr-grace")
    _lapse(row, minutes_ago=5)
    response = _renew(api, space)
    assert response.status_code == 200
    after = PresenceSession.objects.get(pk=row.pk)
    assert (after.revision, after.ended_at, after.end_reason) == (row.revision + 1, None, "")
    assert after.expires_at > timezone.now() + timedelta(minutes=50)
    assert _audits(space, "presence.renewed") == 1


# --- presence-preferences ------------------------------------------------------------------------------------
def test_preference_patch_with_only_an_ended_session_stores_the_preference_and_leaves_the_ended_row():
    space, user, api, row = _started("gmach3-pp-ended")
    api.post(_url(space, "/current/end"))
    response = api.patch(_url(space, "/preferences"), {"hide_on_display": True}, format="json")
    assert response.status_code == 200 and response.data == {"hide_on_display": True}
    assert PresencePreference.objects.get(makerspace=space, account=user).hide_on_display is True
    assert PresenceSession.objects.get(pk=row.pk).hide_on_display is False
    assert _audits(space, "presence.preference_updated") == 1


# --- staff routes: admin-presence-start / now-config / privacy ----------------------------------------------
def _staff_url(space, tail):
    return f"/api/v1/admin/makerspace/{space.pk}/{tail}"


def _staff_space(slug, presence=True):
    space = make_space(slug)
    modules = set(space.enabled_modules or [])
    space.enabled_modules = sorted(modules | {"presence"} if presence else modules - {"presence"})
    space.save(update_fields=["enabled_modules"])
    return space


def test_staff_check_in_after_a_check_out_opens_a_new_session_and_marks_the_old_one_staff_ended():
    space = _staff_space("gmach3-as-reopen")
    person, _ = _roster_member(space)
    boss = authenticated_client(staff_account(space, "gmach3-as-reopen-boss", "space_manager"))
    body = {"account_id": person.pk, "duration_minutes": 60}
    assert boss.post(_staff_url(space, "presence-sessions/check-in"), body, format="json").status_code == 201
    assert boss.post(_staff_url(space, "presence-sessions/check-out"), {"account_id": person.pk}, format="json").status_code == 200
    assert boss.post(_staff_url(space, "presence-sessions/check-in"), body, format="json").status_code == 201
    first, second = PresenceSession.objects.filter(account=person, makerspace=space).order_by("pk")
    assert (first.end_reason, second.ended_at) == ("staff_ended", None)
    assert _audits(space, "presence.started") == 2 and _audits(space, "presence.ended") == 1


def test_now_config_put_live_saves_and_audits_once_and_a_duplicate_section_is_the_typed_400():
    space = _staff_space("gmach3-nc-live")
    boss = authenticated_client(staff_account(space, "gmach3-nc-live-boss", "space_manager"))
    url = _staff_url(space, "presence-now-config")
    ok = boss.put(url, {"sections": ["here_now", "events"]}, format="json")
    assert ok.status_code == 200 and ok.data["sections"] == ["here_now", "events"]
    assert boss.put(url, {"sections": ["here_now", "events"]}, format="json").status_code == 200
    assert _audits(space, "presence.now_config_updated") == 1
    bad = boss.put(url, {"sections": ["here_now", "here_now"]}, format="json")
    assert bad.status_code == 400 and bad.data["code"] == "invalid_sections"
    assert SpaceNowConfig.objects.get(makerspace=space).sections == ["here_now", "events"]


def test_now_config_put_and_privacy_patch_with_the_module_off_are_404_and_write_nothing():
    space = _staff_space("gmach3-nc-off", presence=False)
    boss = authenticated_client(staff_account(space, "gmach3-nc-off-boss", "space_manager"))
    put = boss.put(_staff_url(space, "presence-now-config"), {"sections": ["here_now"]}, format="json")
    patch = boss.patch(_staff_url(space, "presence-sessions/privacy"), {"show_names": True}, format="json")
    assert (put.status_code, patch.status_code) == (404, 404)
    assert not SpaceNowConfig.objects.filter(makerspace=space).exists()
    assert not PresenceSettings.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action__startswith="presence").exists()
