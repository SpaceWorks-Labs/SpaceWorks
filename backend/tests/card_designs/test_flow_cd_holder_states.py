"""EVT-GAP-CD: the holder's own-card routes by card state (active member card vs a revoked one), plus the photo routes on
a programme card (the only kind with a holder photo upload besides event cards).  Answers pinned from probe evtcd-2."""
import pytest

from apps.audit.models import AuditLog
from apps.card_designs import email, tokens
from apps.integrations.models import EmailLog
from apps.makerspaces import member_card_services
from apps.makerspaces.models import MakerspaceMembership, MemberCardSettings
from tests.card_designs.flow_cd_world import build, pair, send
from tests.l3_local.helpers import issue, member
from tests.lock_order_tracker import track_lock_order

pytestmark = pytest.mark.django_db


def _world(slug):
    w = build(slug)
    w.owner2 = member(w.space, "owner2")[0]
    w.card = issue(w.space, MakerspaceMembership.objects.get(makerspace=w.space, user=w.mem), by=w.sm)
    w.rcard = issue(w.space, MakerspaceMembership.objects.get(makerspace=w.space, user=w.owner2), by=w.sm)
    member_card_services.revoke_card(w.sm, w.rcard)
    w.rcard.refresh_from_db()
    assert w.rcard.revoked_at is not None
    return w


def _both(w):
    return (("active", w.mem, {"kind": "member_card", "card_id": w.card.pk}),
            ("revoked", w.owner2, {"kind": "member_card", "card_id": w.rcard.pk}))


def test_settings_patch_requires_a_valid_card():
    w = _world("cdhs-settings")
    for state, actor, kw in _both(w):
        answer = send(actor, "member-card-settings", kw, {"verify_show_name": True}, "patch")
        if state == "active":
            assert pair(answer) == (200, None) and answer.json()["verify_show_name"] is True
        else:
            assert pair(answer) == (404, "not_found")
    assert AuditLog.objects.filter(action="card.verify_optin_changed", makerspace=w.space).count() == 1
    bad = send(w.mem, "member-card-settings", _both(w)[0][2], {"email_format": "gif"}, "patch")
    assert bad.status_code == 400 and "email_format" in bad.json()


def test_email_me_is_queued_once_for_an_active_card_and_refused_for_a_revoked_one():
    w = _world("cdhs-email")
    active, revoked = _both(w)
    with track_lock_order(pii=True) as traces:
        sent = send(active[1], "member-card-email", active[2], {})
    assert [(level, label) for level, label in traces[0][:2]] == [(0, "pii_global"), (0, f"pii_tenant:{w.space.pk}")]
    assert pair(sent) == (202, None) and sent.json() == {"queued": True}
    again = send(active[1], "member-card-email", active[2], {})
    assert pair(again) == (400, "invalid")  # the cool-down stamp refuses a repeat
    refused = send(revoked[1], "member-card-email", revoked[2], {})
    assert pair(refused) == (400, "invalid")
    assert EmailLog.objects.filter(source_kind="card_designs.card").count() == 1


def test_rotate_link_needs_the_public_check_page_on_and_replaces_the_token():
    w = _world("cdhs-rotate")
    active, revoked = _both(w)
    off = send(active[1], "member-card-rotate-link", active[2])
    assert pair(off) == (400, "invalid") and "off" in off.json()["detail"]
    assert pair(send(revoked[1], "member-card-rotate-link", revoked[2])) == (404, "not_found")
    MemberCardSettings.objects.update_or_create(makerspace=w.space, defaults={"public_verify": True})
    old = tokens.live("member_card", w.card)
    old_value = old.token if old else None
    rotated = send(active[1], "member-card-rotate-link", active[2])
    assert pair(rotated) == (200, None) and rotated.json()["check_url"]
    assert tokens.live("member_card", w.card).token != old_value
    assert pair(send(revoked[1], "member-card-rotate-link", revoked[2])) == (404, "not_found")
    assert AuditLog.objects.filter(action="card.verify_link_rotated", makerspace=w.space).count() == 1


def test_photo_cleanup_requires_a_valid_card_and_cutout_opt_out_remains_available():
    w = _world("cdhs-photo")
    for state, actor, kw in _both(w):
        cleanup = send(actor, "member-card-photo-cleanup", kw)
        if state == "active":
            assert pair(cleanup) == (400, "invalid") and "not set up" in cleanup.json()["detail"]
        else:
            assert pair(cleanup) == (404, "not_found")
        for name in ("member-card-photo-accept", "member-card-photo-discard"):
            missing = send(actor, name, kw, {})
            if state == "active":
                assert pair(missing) == (400, None) and "job_id" in missing.json()
            else:
                assert pair(missing) == (404, "not_found")
        asked = send(actor, "member-card-photo-cutout", kw, {"consent": True})
        if state == "active":
            assert pair(asked) == (400, "invalid") and "Add a photo first" in asked.json()["detail"]
        else:  # only a card that is still valid may send a photo to the eraser service
            assert pair(asked) == (404, "not_found")
        no_use = send(actor, "member-card-photo-cutout", kw, {}, "patch")
        assert no_use.status_code == 400 and "use" in no_use.json()
        assert pair(send(actor, "member-card-photo-cutout", kw, {}, "delete")) == (404, "not_found")  # nothing to discard
        opted = send(actor, "member-card-photo-cutout", kw, {"opted_out": True}, "put")
        assert pair(opted) == (200, None) and opted.json()["use"] == "original"
    assert AuditLog.objects.filter(action="card.photo_cutout_requested").count() == 0


def test_wallet_needs_a_valid_card_and_a_configured_platform():
    w = _world("cdhs-wallet")
    active, revoked = _both(w)
    on = send(active[1], "member-card-wallet", {**active[2], "platform": "apple"})
    assert on.status_code == 400 and "platform" in on.json()  # no Apple credentials in this space
    off = send(revoked[1], "member-card-wallet", {**revoked[2], "platform": "apple"})
    assert pair(off) == (400, "invalid") and "valid card" in off.json()["detail"]


def test_holder_photo_routes_only_open_for_an_issued_programme_card():
    from apps.id_programmes import cards as programme_cards
    from tests.id_programmes.test_flow_ip_routes import _world as programme_world
    w = programme_world("cdhs-pphoto")
    pending = programme_cards.add(w.sm, w.prog, name="P", email="p@example.test", user=w.mem)
    revoked = programme_cards.add(w.sm, w.prog, name="R", email="r@example.test", user=w.fsm)
    approved = programme_cards.add(w.sm, w.prog, name="A", email="a2@example.test", user=w.inv)
    programme_cards.decide(w.sm, w.prog, "approve", [revoked.pk, approved.pk])
    programme_cards.decide(w.sm, w.prog, "revoke", [revoked.pk], "left")
    kw = lambda card: {"kind": "programme_card", "card_id": card.pk}  # noqa: E731
    for method, body in (("post", {"content_type": "image/png"}), ("put", {}), ("delete", {})):
        hidden = send(w.mem, "member-card-holder-photo", kw(pending), body, method)
        assert pair(hidden) == (404, "not_found")  # a waiting card is not the holder's yet
    ok = send(w.inv, "member-card-holder-photo", kw(approved), {"content_type": "image/png"})
    assert pair(ok) == (201, None) and ok.json()["object_key"]
    missing = send(w.inv, "member-card-holder-photo", kw(approved), {}, "put")
    assert missing.status_code == 400 and {"object_key", "consent"} <= set(missing.json())
    gone = send(w.inv, "member-card-holder-photo", kw(approved), {}, "delete")
    assert pair(gone) == (200, None) and gone.json() == {"photo_set": False}
    for method, body in (("post", {"content_type": "image/png"}), ("put", {}), ("delete", {})):
        hidden = send(w.fsm, "member-card-holder-photo", kw(revoked), body, method)
        assert pair(hidden) == (404, "not_found")


def test_deferred_card_email_fences_before_reserving_the_log():
    w = _world("cdhs-deferred-lock")
    with track_lock_order(pii=True) as traces:
        log = email._queue_card_email("member_card", w.card)
    assert traces[0][:2] == [(0, "pii_global"), (0, f"pii_tenant:{w.space.pk}")]
    # EmailLog now stores the source primary key as an integer.
    log.refresh_from_db()
    assert (log.makerspace_id, log.source_kind, log.source_id, log.status) == (
        w.space.pk, "card_designs.card", w.card.pk, EmailLog.Status.PENDING,
    )
