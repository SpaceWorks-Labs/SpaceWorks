"""A4 public ID programme join, prefill, photo grant and verified invite acceptance."""
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from django.apps import apps
from django.utils import timezone

from apps.card_designs import storage
from apps.id_programmes import cards, invites, services
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.events.ticketing_helpers import account
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_public_programme_join_page_photo_prefill_and_listing_restore_same_holder(native, key, monkeypatch, settings):
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""
    space, _, _, rows = world(native)
    programme = rows["programme"]
    services.update(rows["role"].member, programme,
                    {"status": "active", "registration_open": True, "photo_mode": "optional", "form_schema": [
                        {"key": "school", "label": "Institution", "type": "text", "saved_details_key": "institution"}]})
    programme.refresh_from_db()
    # Decision 1081(3): the public listing answers only for a public organization (else the typed 404).
    apps.get_model("organizations", "Organization").objects.filter(pk=programme.organization_id).update(public_profile_enabled=True)
    user, other_user = account("a4-public-holder"), account("a4-public-peer")
    from apps.accounts.saved_details.workflow import change_detail
    change_detail(user.pk, "institution", {"operation_id": uuid4(), "expected_version": 0,
        "value": "A4 Institute", "save_consent": True})
    client, other = member_client(user, native), member_client(other_user, native)
    kwargs = {"slug": programme.organization.slug, "programme_slug": programme.slug}
    listing = {"slug": programme.organization.slug}
    monkeypatch.setattr(storage, "presign_staging", lambda k, t, cap: {"url": "https://storage.example/staging/" + k, "method": "PUT"})
    photo_body = {"content_type": "image/png"}
    data = exact(send(client, "public-id-programme-join-photo", kwargs, photo_body), 201)
    assert data["url"].endswith("staging/" + data["object_key"])
    prefill = exact(send(client, "public-id-programme-prefill", kwargs, method="get"))
    assert prefill == {"values": {"school": "A4 Institute"}}
    joined = exact(send(client, "public-id-programme-join", kwargs, {"answers": {}}), 201)
    card = apps.get_model("id_programmes", "IdProgrammeCard").objects.get(pk=joined["card_id"])
    assert (card.user_id, card.email, card.status, joined["state"]) == (user.pk, user.email, "pending", "waiting")
    audit(space, "id_programme.card_requested", card)
    def reads():
        result = exact(send(client, "public-id-programme", kwargs, method="get"))
        assert (result["slug"], result["state"]) == (programme.slug, "waiting")
        # Q-I7 / 486/494: host-space membership is deliberately unnecessary.
        result = exact(send(other, "public-id-programme", kwargs, method="get"))
        assert (result["slug"], result["state"]) == (programme.slug, "open")
        assert exact(send(other, "public-id-programme-prefill", kwargs, method="get")) == {"values": {}}
        assert [r["slug"] for r in exact(send(other, "public-organization-id-programmes", listing, method="get"))] == [programme.slug]
    reads()
    calls = [("public-id-programme", {}, "get"), ("public-id-programme-prefill", {}, "get"),
             ("public-id-programme-join-photo", photo_body, "post"), ("public-id-programme-join", {"answers": {}}, "post")]
    def restored():
        reads()
        assert exact(send(client, "public-id-programme-prefill", kwargs, method="get")) == prefill
        exact(send(client, "public-id-programme-join-photo", kwargs, photo_body), 201)
        joined_peer = exact(send(other, "public-id-programme-join", kwargs, {"answers": {}}), 201)
        assert type(card).objects.get(pk=joined_peer["card_id"]).user_id == other_user.pk
    off_restore(space, key, [lambda fresh, n=n, b=b, m=m: send(client, n, kwargs, b, m)
        for n, b, m in calls], restored=restored)
    before = domain_snapshot()
    field, original = disable(space, key)
    with no_domain_writes():
        assert exact(send(other, "public-organization-id-programmes", listing, method="get")) == []
        exact(send(other, "public-id-programme", kwargs, method="get"), 404, "not_found")
    assert domain_snapshot() == before
    restore(space, field, original)
    reads()


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.id_programmes"])
def test_verified_invite_accept_links_exact_account_and_is_inert_while_off(native, key):
    space, _, _, rows = world(native)
    user = account("a4-id-invite")
    type(user).objects.filter(pk=user.pk).update(email_verified_at=timezone.now())
    user.refresh_from_db()
    card = cards.add(rows["role"].member, rows["programme"], name="A4 invite", email=user.email)
    token = uuid4().hex
    type(card).objects.filter(pk=card.pk).update(invite_digest=invites._digest(token))
    client = member_client(user, native)
    kwargs, body, name = {}, {"card": card.pk, "invite": token}, "member-id-programme-invite-accept"
    data = exact(send(client, name, kwargs, body))
    assert data == {"card_id": card.pk, "status": "pending"}
    card.refresh_from_db()
    assert (card.user_id, card.invite_digest) == (user.pk, "")
    audit(space, "id_programme.card_linked", card)
    pending_user = account("a4-id-invite-pending")
    type(pending_user).objects.filter(pk=pending_user.pk).update(email_verified_at=timezone.now())
    pending_user.refresh_from_db()
    pending = cards.add(rows["role"].member, rows["programme"], name="A4 pending invite", email=pending_user.email)
    type(pending).objects.filter(pk=pending.pk).update(invite_digest=invites._digest(token))
    pending_client = member_client(pending_user, native)
    pending_body = {"card": pending.pk, "invite": token}
    peer = member_client(account("a4-invite-unrelated"), native)
    def outsider():
        # Invite bearer is not sufficient after consumption; missing/wrong token
        # is hidden identically, independent of tenant standing (494/Q-I7).
        with no_domain_writes():
            exact(send(peer, name, {}, body), 404, "not_found")
            exact(send(peer, name, {}, {**body, "card": 2147483647}), 404, "not_found")
    def restored():
        assert exact(send(pending_client, name, {}, pending_body)) == {"card_id": pending.pk, "status": "pending"}
        assert type(pending).objects.get(pk=pending.pk).user_id == pending_user.pk
        assert type(card).objects.get(pk=card.pk).user_id == user.pk
    off_restore(space, key, [lambda fresh: send(client, name, {}, body),
        lambda fresh: send(pending_client, name, {}, pending_body)], outsider=outsider, restored=restored)
