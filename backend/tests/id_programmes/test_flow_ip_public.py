"""EVT-GAP-CD: the public join, join-photo and invite-accept routes, by programme state and caller.

A programme is joinable only while it is `active` (draft, closed and archived-and-closed ones read as missing, with the
same body as a slug that never existed) and, to be asked, `registration_open`. Any ACTIVE account may join (no membership
needed, Q-I7); anonymous is 401 and a restricted account 403. Pinned from the code paths in `join.py` / `invites.py`."""
import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditLog
from apps.id_programmes import cards as programme_cards, invites, services
from apps.id_programmes import join as programme_join
from apps.id_programmes.models import IdProgrammeCard
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import Makerspace
from tests.card_designs.flow_cd_world import pair, send
from tests.id_programmes.test_flow_ip_routes import _world

pytestmark = pytest.mark.django_db


def _url(w, programme=None):
    programme = programme or w.prog
    return {"slug": w.org.slug, "programme_slug": programme.slug}


def test_join_by_programme_state_and_caller():
    w = _world("ipp-join")
    url = _url(w)
    anonymous = send(None, "public-id-programme-join", url, {})
    assert pair(anonymous) == (401, "not_authenticated")
    private = send(w.mem, "public-id-programme-join", url, {})
    absent = send(w.mem, "public-id-programme-join", {**url, "programme_slug": "not-found"}, {})
    assert pair(private) == pair(absent) == (404, "not_found")
    assert private.json() == absent.json()
    w.org.public_profile_enabled = True
    w.org.save(update_fields=["public_profile_enabled"])
    w.mem.access_status = "restricted"
    w.mem.save(update_fields=["access_status"])
    assert pair(send(w.mem, "public-id-programme-join", url, {})) == (403, "permission_denied")
    w.mem.access_status = "active"
    w.mem.save(update_fields=["access_status"])
    joined = send(w.mem, "public-id-programme-join", url, {"answers": {}})
    assert pair(joined) == (201, None) and IdProgrammeCard.objects.filter(programme=w.prog, user=w.mem).count() == 1
    again = send(w.mem, "public-id-programme-join", url, {"answers": {}})
    assert again.status_code == 400 and "already asked" in again.json()["detail"]
    # Not joinable: closed (and so archived), draft, or registration switched off; and a slug that never existed.
    services.update(w.sm, w.prog, {"registration_open": False})
    shut = send(w.inv, "public-id-programme-join", url, {"answers": {}})
    assert shut.status_code == 400 and "not taking requests" in shut.json()["detail"]
    missing = send(w.inv, "public-id-programme-join", {**url, "programme_slug": "no-such-programme"}, {"answers": {}})
    assert pair(missing) == (404, "not_found")
    for status in ("closed", "draft"):
        services.update(w.sm, w.prog, {"status": status})
        hidden = send(w.inv, "public-id-programme-join", url, {"answers": {}})
        assert pair(hidden) == (404, "not_found") and hidden.json() == missing.json(), status
    assert IdProgrammeCard.objects.filter(programme=w.prog, user=w.inv).count() == 0


@pytest.mark.parametrize("archived", [True, False], ids=["archived", "paused"])
def test_unservable_programme_host_is_hidden_and_refuses_join(archived):
    w = _world("ipp-unservable")
    w.org.public_profile_enabled = True
    w.org.save(update_fields=["public_profile_enabled"])
    url = _url(w)
    listing = {"slug": w.org.slug}
    public_list = "public-organization-id-programmes"
    join_route = "public-id-programme-join"
    assert pair(send(None, "public-id-programme", url, method="get")) == (200, None)
    assert len(send(None, public_list, listing, method="get").json()) == 1
    observed = programme_join.programme_by_slug(w.org.slug, w.prog.slug)
    if archived:
        Makerspace.objects.filter(pk=w.space.pk).update(archived_at=timezone.now())
    else:
        Makerspace.objects.filter(pk=w.space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)

    audit_before = AuditLog.objects.count()
    notices_before = NotificationEnvelope.objects.count()
    hidden_list = send(None, public_list, listing, method="get")
    assert pair(hidden_list) == (200, None) and hidden_list.json() == []
    payload = {"answers": {}}
    hidden = send(w.mem, join_route, url, payload)
    missing = send(w.mem, join_route, {**url, "programme_slug": "no-such-programme"}, payload)
    assert pair(hidden) == pair(missing) == (404, "not_found")
    assert hidden.json() == missing.json()
    with pytest.raises(NotFound) as refused:
        programme_join.join(w.mem, observed, answers={})
    assert (refused.value.status_code, refused.value.get_codes()) == (404, "not_found")
    assert list(IdProgrammeCard.objects.filter(programme=w.prog).values_list("pk", flat=True)) == [w.card.pk]
    assert AuditLog.objects.count() == audit_before
    assert NotificationEnvelope.objects.count() == notices_before


def test_join_photo_presign_by_programme_state_and_photo_mode():
    w = _world("ipp-photo")
    w.org.public_profile_enabled = True
    w.org.save(update_fields=["public_profile_enabled"])
    url = _url(w)
    body = {"content_type": "image/png"}
    assert pair(send(None, "public-id-programme-join-photo", url, body)) == (401, "not_authenticated")
    services.update(w.sm, w.prog, {"photo_mode": "none"})
    none_mode = send(w.mem, "public-id-programme-join-photo", url, body)  # a programme that takes no photos
    assert pair(none_mode) == (400, "invalid") and "does not take photos" in none_mode.json()["detail"]
    services.update(w.sm, w.prog, {"photo_mode": "optional"})
    ok = send(w.mem, "public-id-programme-join-photo", url, body)
    assert pair(ok) == (201, None) and ok.json()["object_key"].startswith(f"card-photos/{w.space.pk}/")
    assert send(w.mem, "public-id-programme-join-photo", url, {}).status_code == 400
    services.update(w.sm, w.prog, {"status": "closed"})
    hidden = send(w.mem, "public-id-programme-join-photo", url, body)
    missing = send(w.mem, "public-id-programme-join-photo", {**url, "programme_slug": "nope"}, body)
    assert pair(hidden) == pair(missing) == (404, "not_found") and hidden.json() == missing.json()
    w.mem.access_status = "restricted"
    w.mem.save(update_fields=["access_status"])
    services.update(w.sm, w.prog, {"status": "active"})
    assert pair(send(w.mem, "public-id-programme-join-photo", url, body)) == (403, "permission_denied")


def _invite(w, email):
    card = programme_cards.add(w.sm, w.prog, name="Invitee", email=email)
    token = "invite-token-for-" + str(card.pk)
    IdProgrammeCard.objects.filter(pk=card.pk).update(invite_digest=invites._digest(token))
    return card, token


def test_invite_accept_links_only_the_exact_verified_account_and_hides_everything_else():
    w = _world("ipp-invite")
    card, token = _invite(w, w.mem.email)
    body = {"card": card.pk, "invite": token}
    assert pair(send(None, "member-id-programme-invite-accept", {}, body)) == (401, "not_authenticated")
    before = AuditLog.objects.count()
    wrong = send(w.mem, "member-id-programme-invite-accept", {}, {**body, "invite": "wrong"})
    absent = send(w.mem, "member-id-programme-invite-accept", {}, {"card": 2147483647, "invite": token})
    assert pair(wrong) == pair(absent) == (404, "not_found") and wrong.json() == absent.json()
    assert AuditLog.objects.count() == before
    unverified = send(w.mem, "member-id-programme-invite-accept", {}, body)
    assert unverified.status_code == 400 and "Verify your email" in unverified.json()["detail"]
    w.mem.email_verified_at = timezone.now()
    w.mem.save(update_fields=["email_verified_at"])
    w.inv.email_verified_at = timezone.now()
    w.inv.save(update_fields=["email_verified_at"])
    other = send(w.inv, "member-id-programme-invite-accept", {}, body)  # a different account holding the right token
    assert other.status_code == 400 and "email address the invite was sent to" in other.json()["detail"]
    accepted = send(w.mem, "member-id-programme-invite-accept", {}, body)
    assert pair(accepted) == (200, None) and accepted.json() == {"card_id": card.pk, "status": "pending"}
    card.refresh_from_db()
    assert card.user_id == w.mem.pk and card.invite_digest == ""
    assert AuditLog.objects.filter(action="id_programme.card_linked", target_id=str(card.pk)).count() == 1
    replay = send(w.mem, "member-id-programme-invite-accept", {}, body)  # a linked card no longer matches
    assert pair(replay) == (404, "not_found")


def test_invite_accept_works_for_an_archived_programme_and_is_inert_when_the_feature_is_off():
    w = _world("ipp-invite-state")
    gone = send(w.sm, "admin-id-programme-archive", {"pk": w.prog.pk})
    assert gone.status_code == 200
    w.mem.email_verified_at = timezone.now()
    w.mem.save(update_fields=["email_verified_at"])
    card, token = _invite(w, w.mem.email)
    accepted = send(w.mem, "member-id-programme-invite-accept", {}, {"card": card.pk, "invite": token})
    assert pair(accepted) == (200, None)  # decision recorded: archive does not revoke a pending invitation
    card2, token2 = _invite(w, "second@example.test")
    w.space.enabled_features = [f for f in w.space.enabled_features if f != "membership.id_programmes"]
    w.space.save(update_fields=["enabled_features"])
    off = send(w.mem, "member-id-programme-invite-accept", {}, {"card": card2.pk, "invite": token2})
    assert pair(off) == (404, "not_found")
