"""HTTP geofence, strict-input and replay proofs missing from the presence census."""
from datetime import UTC, datetime, timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.presence.models import PresenceSession
from tests.notifications.routes_support_cx11b_g6 import world
from tests.presence.routes_support_cx11b_g6 import seed
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_presence]
BODY = {"duration_minutes": 60, "latitude": 0, "longitude": 0, "accuracy": 5}


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("changes,code", [
    ({"latitude": None, "longitude": None, "accuracy": None}, "location_required"),
    ({"latitude": 10, "longitude": 10}, "outside_geofence"),
    ({"accuracy": 50.01}, "location_inaccurate"),
    ({"duration_minutes": 61}, "invalid_preset"),
    ({"status": "working"}, "project_required"),
])
def test_start_refusal_has_exact_code_and_no_attempted_domain_write(native, changes, code):
    space, person, client, _, _ = world(native)
    seed(space, person, session=False)
    body = {**BODY, **changes}
    body = {key: value for key, value in body.items() if value is not None}
    before, audits = list(PresenceSession.objects.values()), AuditLog.objects.count()
    with no_domain_writes():
        response = client.post(reverse("presence-start", kwargs={"makerspace_slug": space.slug}), body, format="json")
    assert response.status_code == 400
    assert response.data["code"] == code
    assert list(PresenceSession.objects.values()) == before
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("field,value,error", [
    ("latitude", 91, "max_value"), ("longitude", -181, "min_value"),
    ("accuracy", -1, "min_value"), ("duration_minutes", 14, "min_value"),
    ("duration_minutes", 481, "max_value"), ("status", "<script>bad</script>", "invalid_choice"),
    ("account_id", 1, "invalid"),
])
def test_start_serializer_preserves_field_keyed_errors_and_rejects_extra_identity(native, field, value, error):
    space, person, client, _, _ = world(native)
    seed(space, person, session=False)
    before, audits = list(PresenceSession.objects.values()), AuditLog.objects.count()
    with no_domain_writes():
        response = client.post(reverse("presence-start", kwargs={"makerspace_slug": space.slug}),
                               {**BODY, field: value}, format="json")
    assert response.status_code == 400
    assert set(response.data) == {field}
    errors = response.data[field]
    assert [item.code for item in (errors if isinstance(errors, list) else [errors])] == [error]
    assert list(PresenceSession.objects.values()) == before
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("instant", [datetime(2026, 3, 8, 6, 59, tzinfo=UTC),
                                    datetime(2026, 11, 1, 5, 59, tzinfo=UTC)])
def test_start_and_end_retries_keep_one_session_and_one_audit_across_dst(native, instant, monkeypatch):
    monkeypatch.setattr(timezone, "now", lambda: instant)
    space, person, client, _, _ = world(native)
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    seed(space, person, session=False)
    args = {"makerspace_slug": space.slug}
    before = AuditLog.objects.count()
    for _ in range(2):
        cache.clear()
        response = client.post(reverse("presence-start", kwargs=args), BODY, format="json")
        assert response.status_code == 201
        assert response.data["active"] is True
    row = PresenceSession.objects.get(makerspace=space, account=person)
    assert (row.started_at, row.expires_at) == (instant, instant + timedelta(minutes=60))
    assert AuditLog.objects.filter(action="presence.started", target_id=str(row.pk)).count() == 1
    for _ in range(2):
        response = client.post(reverse("presence-end", kwargs=args), {}, format="json")
        assert response.status_code == 200
        assert (response.data["active"], response.data["session"]) == (False, None)
    row.refresh_from_db()
    assert (row.ended_at, row.ended_by_id, row.end_reason) == (instant, person.pk, "user_ended")
    assert PresenceSession.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(action="presence.ended", target_id=str(row.pk)).count() == 1
    assert AuditLog.objects.count() == before + 2


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("show_names,allow_opt_out,hidden", [
    (True, True, False), (True, True, True), (True, False, True), (False, True, False)])
def test_empty_current_read_keeps_display_policy_without_creating_session(native, show_names, allow_opt_out, hidden):
    from apps.presence.models import PresencePreference, PresenceSettings
    space, person, client, _, _ = world(native)
    PresenceSettings.objects.create(makerspace=space, show_names=show_names, allow_personal_opt_out=allow_opt_out)
    PresencePreference.objects.create(makerspace=space, account=person, hide_on_display=hidden)
    before = (list(PresenceSettings.objects.values()), list(PresencePreference.objects.values()), AuditLog.objects.count())
    with no_domain_writes():
        response = client.get(reverse("presence-current", kwargs={"makerspace_slug": space.slug}))
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert response.data == {"active": False, "session": None, "renewable": None,
        "presets": [60, 120, 180, 240], "personal_opt_out_allowed": allow_opt_out,
        "names_displayed": show_names and not (allow_opt_out and hidden)}
    assert PresenceSession.objects.filter(makerspace=space, account=person).count() == 0
    assert (list(PresenceSettings.objects.values()), list(PresencePreference.objects.values()), AuditLog.objects.count()) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("hidden_by", ["profile", "presence", "space", "consent", "minor"])
def test_here_now_hides_name_and_photo_by_each_privacy_fence_then_restores(hidden_by, native, settings):
    from rest_framework.test import APIClient
    from apps.inventory.public_image_storage import public_url
    from apps.makerspaces.models import MinorProfile
    from apps.makerspaces.models_account_profile import AccountProfile
    from apps.makerspaces.models_profiles import PublicHandle
    from apps.makerspaces.public_profile_handles import ensure_default_handle
    from apps.presence.models import PresenceSettings
    from apps.presence.models_anthias import SpaceNowConfig
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    settings.PUBLIC_APP_BASE_URL = "http://testserver"
    space, person, client, _, _ = world(native)
    row, _, _ = seed(space, person)
    assert ensure_default_handle(person) is True
    handle = PublicHandle.objects.get(user=person)
    AccountProfile.objects.filter(user=person).update(public_visible=True, public_consented_at=timezone.now(),
        headline="WP4 private headline", avatar_key="public/wp4-avatar.webp", status="", status_note="", skills=[])
    SpaceNowConfig.objects.create(makerspace=space, sections=["here_now"], privacy="profiles", refresh_seconds=30)
    url = reverse("public-presence-here-now", kwargs={"makerspace_slug": space.slug})
    anon = APIClient()
    expected = {"handle": handle.handle, "display_name": person.display_name or person.username,
        "avatar_url": public_url("public/wp4-avatar.webp") or None, "headline": "WP4 private headline",
        "status": None, "skills": [], "presence_status": "visiting", "since": row.started_at.isoformat()}
    audits = AuditLog.objects.count()
    public_before = anon.get(url)
    assert public_before.status_code == 200
    assert (public_before.data["total"], public_before.data["others_count"]) == (1, 0)
    assert len(public_before.data["people"]) == 1
    assert public_before.data["people"][0] == expected
    if hidden_by == "profile":
        AccountProfile.objects.filter(user=person).update(is_visible=False)
    elif hidden_by == "presence":
        PresenceSession.objects.filter(pk=row.pk).update(hide_on_display=True)
    elif hidden_by == "space":
        PresenceSettings.objects.filter(makerspace=space).update(show_names=False)
    elif hidden_by == "minor":
        MinorProfile.objects.create(makerspace=space, user=person, declared_under_age=True)
    else:
        AccountProfile.objects.filter(user=person).update(public_consented_at=None)
    with no_domain_writes():
        hidden = anon.get(url)
        signed_in = client.get(url)
    assert hidden.status_code == 200
    assert hidden.data == {"audience": "public", "total": 1, "others_count": 1, "people": []}
    assert signed_in.status_code == 200
    assert (signed_in.data["total"], signed_in.data["others_count"], len(signed_in.data["people"])) == (
        (1, 0, 1) if hidden_by == "consent" else (1, 1, 0))
    original = switch(space, "presence")
    with no_domain_writes():
        disabled = anon.get(url)
    assert (disabled.status_code, disabled.data["code"]) == (404, "not_found")
    switch(space, "presence", original=original)
    AccountProfile.objects.filter(user=person).update(is_visible=True, public_consented_at=timezone.now())
    MinorProfile.objects.filter(makerspace=space, user=person).update(declared_under_age=False)
    PresenceSession.objects.filter(pk=row.pk).update(hide_on_display=False)
    PresenceSettings.objects.filter(makerspace=space).update(show_names=True)
    restored = anon.get(url)
    assert (restored.status_code, restored.data) == (200, public_before.data)
    assert PresenceSession.objects.filter(makerspace=space, account=person).count() == 1
    assert AuditLog.objects.count() == audits
