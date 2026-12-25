"""GAP-MEMBER3C (1150, 1169): the platform capability purge (API), the three `/control/` makerspace pages and the card scan.

Every refusal is asserted as a refusal (exact status, exact message) and every refused write is shown to change nothing.
"""
import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PlatformPiiAccessGrant, StaffInvitation, User
from apps.audit.models import AuditLog
from apps.makerspaces import security_settings
from apps.makerspaces import member_card_services
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MakerspaceSecurityLock
from apps.presence.models import PresenceSession, PresenceSettings
from apps.procurement.models import ToBuyItem
from tests.accounts.reauth_helpers import force_recent_control_login
from tests.r2_superadmin_local.helpers import api, manager, space, superadmin

pytestmark = pytest.mark.django_db
KEY = "machines.tobuy"


def _off(lab, key=KEY):
    lab.refresh_from_db()
    lab.enabled_features = [k for k in lab.enabled_features if k != key]
    lab.save(update_fields=["enabled_features"])


def _lab(slug):
    lab = space(slug)
    ToBuyItem.objects.create(makerspace=lab, kind="printing", name="PLA")
    ToBuyItem.objects.create(makerspace=lab, kind="hardware", name="Probe")
    return lab


def _audits(lab, action):
    return AuditLog.objects.filter(makerspace=lab, action=action).count()


def test_the_platform_purge_refuses_a_mismatch_a_switched_on_key_and_an_unknown_key_then_deletes_once():
    lab, root = _lab("gm3y-api-purge"), superadmin("gm3y-api-purge-root")
    client = api(root)
    url = f"/api/v1/admin/platform/spaces/{lab.pk}/capability-purge"
    before = ToBuyItem.objects.filter(makerspace=lab).count()
    mismatch = client.post(url, {"key": KEY, "confirm": "nope"}, format="json")
    assert mismatch.status_code == 400 and mismatch.json()["code"] == "confirm_mismatch"
    on = client.post(url, {"key": KEY, "confirm": KEY}, format="json")
    assert on.status_code == 409 and on.json()["code"] == "purge_refused" and "still switched on" in on.json()["detail"]
    _off(lab)
    unknown = client.post(url, {"key": "no.such", "confirm": "no.such"}, format="json")
    assert unknown.status_code == 409 and unknown.json()["code"] == "purge_refused"
    assert "has no purgeable data of its own" in unknown.json()["detail"]
    assert ToBuyItem.objects.filter(makerspace=lab).count() == before and _audits(lab, "makerspace.capability_purged") == 0
    done = client.post(url, {"key": KEY, "confirm": KEY}, format="json")
    assert done.status_code == 200 and done.json() == {"key": KEY, "counts": {"to_buy_items": 1}}
    assert list(ToBuyItem.objects.filter(makerspace=lab).values_list("kind", flat=True)) == ["hardware"]
    assert _audits(lab, "makerspace.capability_purge_started") == 1 and _audits(lab, "makerspace.capability_purged") == 1


def test_the_platform_purge_refuses_a_space_manager_403_a_stale_session_403_and_an_unknown_space_404():
    lab = _lab("gm3y-api-purge-roles")
    _off(lab)
    boss = api(manager(lab))
    url = f"/api/v1/admin/platform/spaces/{lab.pk}/capability-purge"
    refused = boss.post(url, {"key": KEY, "confirm": KEY}, format="json")
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    from rest_framework.test import APIClient
    stale = APIClient(HTTP_HOST="localhost")
    stale.force_authenticate(user=superadmin("gm3y-api-purge-stale"))
    assert stale.post(url, {"key": KEY, "confirm": KEY}, format="json").status_code == 403
    ghost = api(superadmin("gm3y-api-purge-root2")).post("/api/v1/admin/platform/spaces/999999999/capability-purge",
                                                         {"key": KEY, "confirm": KEY}, format="json")
    assert (ghost.status_code, ghost.json()["code"]) == (404, "not_found")
    assert ToBuyItem.objects.filter(makerspace=lab).count() == 2 and _audits(lab, "makerspace.capability_purged") == 0


def _control(name):
    root = User.objects.create_user(username=name, password="Gm3y control password 19!", account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    client = Client(HTTP_HOST="localhost")
    force_recent_control_login(client, root)
    return client, root


def _messages(response):
    return [str(m) for m in response.context["messages"]]


def test_the_control_capability_purge_page_refuses_a_mismatch_and_a_switched_on_key_then_purges_once():
    lab = _lab("gm3y-ctl-purge")
    client, _root = _control("gm3y-ctl-purge-root")
    url = reverse("admin:makerspaces_makerspace_capability_purge", args=[lab.pk])
    wrong = client.post(url, {"key": KEY, "confirm": "nope"}, follow=True)
    assert "Type the capability key exactly to confirm the purge." in _messages(wrong)
    on = client.post(url, {"key": KEY, "confirm": KEY}, follow=True)
    assert f"{KEY} is still switched on. Switch it off first -- purging is a separate, irreversible step." in _messages(on)
    assert ToBuyItem.objects.filter(makerspace=lab).count() == 2 and _audits(lab, "makerspace.capability_purged") == 0
    _off(lab)
    done = client.post(url, {"key": KEY, "confirm": KEY}, follow=True)
    assert f"Purged {KEY} data (to_buy_items: 1)." in _messages(done)
    assert list(ToBuyItem.objects.filter(makerspace=lab).values_list("kind", flat=True)) == ["hardware"]
    assert _audits(lab, "makerspace.capability_purged") == 1


def test_the_control_pages_answer_an_unknown_space_a_space_manager_and_anonymous_alike_with_no_change():
    lab = _lab("gm3y-ctl-roles")
    _off(lab)
    staff = manager(lab)
    urls = {name: reverse(f"admin:makerspaces_makerspace_{name}", args=[lab.pk])
            for name in ("capability_purge", "create_staff_account", "security")}
    bodies = {"capability_purge": {"key": KEY, "confirm": KEY}, "create_staff_account": {"email": "x@example.test", "roles": ["inventory_manager"]},
              "security": {"action": "set", "key": "security.staff_ip_allowlist", "value": "198.51.100.9/24"}}
    for name, url in urls.items():
        ghost = reverse(f"admin:makerspaces_makerspace_{name}", args=[10**9])
        assert _control(f"gm3y-ctl-roles-root-{name}")[0].post(ghost, bodies[name]).status_code == 403, name
        boss = Client(HTTP_HOST="localhost")  # the control gate ends a refused session, so each probe signs in again
        boss.force_login(staff)
        assert boss.post(url, bodies[name]).status_code == 403, name
        anonymous = Client(HTTP_HOST="localhost").post(url, bodies[name])
        assert anonymous.status_code == 302 and anonymous["Location"].startswith(reverse("admin:login")), name
    assert ToBuyItem.objects.filter(makerspace=lab).count() == 2 and not StaffInvitation.objects.exists()
    assert not MakerspaceSecurityLock.objects.exists() and _audits(lab, "makerspace.security_setting_changed") == 0


def test_the_control_staff_invitation_page_sends_one_invitation_and_refuses_a_bad_email_or_role_or_a_space_without_email():
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    lab = live_space("gm3y-ctl-staff", MODULE_KEYS)
    lab.enabled_features = sorted({*lab.enabled_features, "staff.invitations"})
    lab.save(update_fields=["enabled_features"])
    client, _root = _control("gm3y-ctl-staff-root")
    url = reverse("admin:makerspaces_makerspace_create_staff_account", args=[lab.pk])
    assert client.get(url).status_code == 200
    for body in ({"email": "not-an-email", "roles": ["inventory_manager"]}, {"email": "new@example.test", "roles": ["no_such_role"]},
                 {"email": "new@example.test", "roles": []}):
        page = client.post(url, body)
        assert page.status_code == 200 and page.context["form"].errors, body
    assert not StaffInvitation.objects.exists() and _audits(lab, "staff_invitation.sent") == 0
    sent = client.post(url, {"email": "New@Example.test", "roles": ["inventory_manager"]}, follow=True)
    assert sent.redirect_chain[-1][0] == reverse("admin:makerspaces_makerspace_change", args=[lab.pk])
    assert any(m.startswith("Invitation sent.") for m in _messages(sent))
    invite = StaffInvitation.objects.get()
    assert invite.role_snapshot == ["inventory_manager"] and invite.accepted_at is None and invite.makerspace_id == lab.pk
    assert _audits(lab, "staff_invitation.sent") == 1
    lab.enabled_modules = [m for m in lab.enabled_modules if m != "email"]
    lab.save(update_fields=["enabled_modules"])
    off = client.post(url, {"email": "other@example.test", "roles": ["inventory_manager"]})
    assert off.status_code == 200 and off.context["form"].non_field_errors()
    assert StaffInvitation.objects.count() == 1 and _audits(lab, "staff_invitation.sent") == 1


def test_the_control_security_page_sets_locks_and_unlocks_once_each_and_refuses_the_rest_with_exact_messages():
    lab = space("gm3y-ctl-security")
    client, root = _control("gm3y-ctl-security-root")
    url = reverse("admin:makerspaces_makerspace_security", args=[lab.pk])
    saved = client.post(url, {"action": "set", "key": "security.staff_ip_allowlist", "value": "198.51.100.9/24"}, follow=True)
    assert "Saved." in _messages(saved)
    rows = {row["key"]: row for row in security_settings.effective(lab)}
    assert rows["security.staff_ip_allowlist"]["value"] == ["198.51.100.0/24"]
    assert _audits(lab, "makerspace.security_setting_changed") == 1
    locked = client.post(url, {"action": "lock", "key": "security.passkeys_allowed", "note": "authenticator only"}, follow=True)
    assert "Saved." in _messages(locked) and MakerspaceSecurityLock.objects.filter(makerspace=lab).count() == 1
    assert _audits(lab, "makerspace.security_setting_locked") == 1
    unlocked = client.post(url, {"action": "unlock", "key": "security.passkeys_allowed"}, follow=True)
    assert "Saved." in _messages(unlocked) and not MakerspaceSecurityLock.objects.filter(makerspace=lab).exists()
    assert _audits(lab, "makerspace.security_setting_unlocked") == 1
    changed = _audits(lab, "makerspace.security_setting_changed")
    no_key = client.post(url, {"action": "set", "key": "", "value": "x"}, follow=True)
    assert "Choose a setting." in _messages(no_key)
    bad_action = client.post(url, {"action": "explode"}, follow=True)
    assert "Check the form and try again." in _messages(bad_action)
    no_window = client.post(url, {"action": "close_pii"}, follow=True)
    assert "Personal data access is not open here." in _messages(no_window)
    assert _audits(lab, "makerspace.security_setting_changed") == changed and not PlatformPiiAccessGrant.objects.exists()
    Makerspace.objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    closed = client.post(url, {"action": "open_pii", "reason": "Investigating a disputed loan"}, follow=True)
    assert "This makerspace is not available." in _messages(closed) and not PlatformPiiAccessGrant.objects.exists()


def test_a_staffed_card_scan_checks_the_holder_in_once_and_refuses_a_short_unknown_or_foreign_scan():
    from tests.accounts.account_factories import make_staff
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.switch_matrix_object_helpers import client_for
    from tests.payments.account_helpers import make_payer
    from tests.presence.fence_helpers import fence
    lab, elsewhere = live_space("gm3y-card-scan", MODULE_KEYS), live_space("gm3y-card-scan-b", MODULE_KEYS)
    fence(lab)
    PresenceSettings.objects.get_or_create(makerspace=lab)
    staff = make_staff(lab, username="gm3y-card-desk", access_status="active")
    holder, stranger = make_payer("gm3y-card-holder", lab), make_payer("gm3y-card-away", elsewhere)
    card = member_card_services.issue_card(staff, MakerspaceMembership.objects.get(user=holder, makerspace=lab))
    foreign = member_card_services.issue_card(make_staff(elsewhere, username="gm3y-card-desk-b", access_status="active"),
                                              MakerspaceMembership.objects.get(user=stranger, makerspace=elsewhere))
    client = client_for(staff, lab, False)
    url = reverse("admin-member-card-presence", args=[lab.pk])
    payload = member_card_services.active_qr(card).payload
    short = client.post(url, {"payload": payload, "duration_minutes": 61}, format="json")
    assert short.status_code == 400 and short.data["code"] == "invalid_preset"
    unknown = client.post(url, {"payload": "0" * 32, "duration_minutes": 60}, format="json")
    away = client.post(url, {"payload": member_card_services.active_qr(foreign).payload, "duration_minutes": 60}, format="json")
    assert (unknown.status_code, unknown.data) == (away.status_code, away.data) and unknown.status_code == 404
    assert not PresenceSession.objects.exists() and _audits(lab, "card.scanned_for_checkin") == 0
    done = client.post(url, {"payload": payload, "duration_minutes": 60}, format="json")
    assert done.status_code == 201, done.data
    session = PresenceSession.objects.get(makerspace=lab, account=holder)
    assert done.data == {"session_id": session.pk, "account_id": holder.pk}
    assert _audits(lab, "card.scanned_for_checkin") == 1 and not PresenceSession.objects.filter(account=stranger).exists()
