"""backend-B17 r2 F4/F9: the card and account are read again right before anything leaves, for every card type."""
import pytest
from django.utils import timezone

from apps.card_designs import cutouts
from apps.card_designs.models import CardPhotoCutout, WalletPass
from apps.card_designs.wallet import push
from apps.card_designs.wallet.content import pass_content
from apps.events.models import Event
from apps.id_programmes import cards as programme_cards
from apps.id_programmes.models import IdProgrammeCard
from apps.makerspaces.models import MemberCard
from tests.card_designs.flow_cd_world import rich_world

pytestmark = pytest.mark.django_db


def _card(w, kind):
    programme_cards.decide(w.sm, w.prog, "approve", [w.pc.pk])
    IdProgrammeCard.objects.filter(pk=w.pc.pk).update(user=w.mem)
    Event.objects.filter(pk=w.event.pk).update(status="published")
    card = {"member_card": w.mc, "staff_card": w.sc, "programme_card": w.pc, "event_card": w.ec}[kind]
    card.refresh_from_db()
    return card


def _holder(kind, card):
    from apps.card_designs.holders import spec_for
    from apps.accounts.models import User
    return User.objects.get(pk=spec_for(kind).account_id(card))


@pytest.mark.parametrize("kind", ["member_card", "staff_card", "programme_card", "event_card"])
def test_no_wallet_update_carries_the_name_of_a_departing_account(kind, monkeypatch):
    w = rich_world(f"b17-send-{kind[:5]}")
    card = _card(w, kind)
    row = WalletPass.objects.create(makerspace=w.space, platform="google", serial=kind, **{kind: card})
    before = pass_content(kind, card)
    assert before["name"]
    user = _holder(kind, card)
    type(user).objects.filter(pk=user.pk).update(deletion_requested_at=timezone.now())
    assert pass_content(kind, card)["name"] == ""
    sent = []
    monkeypatch.setattr("apps.card_designs.wallet.google.push_update",
                        lambda _row, content: sent.append(content["name"]) or True)
    push.deliver(row, before, row.generation)  # content built before the account was closed
    assert sent == [""]


@pytest.mark.parametrize("kind", ["member_card", "programme_card", "event_card"])
def test_a_queued_eraser_job_sends_nothing_for_a_revoked_card(kind, monkeypatch):
    w = rich_world(f"b17-queued-{kind[:5]}")
    card = _card(w, kind)
    stored = {"photo_object_key": "card-photos/q", "photo_size_bytes": 5}
    if kind == "member_card":  # a member card holds its photo and the consent for it together
        stored |= {"photo_content_type": "image/png", "photo_consent_at": timezone.now(), "photo_consent_version": "v1"}
    type(card).objects.filter(pk=card.pk).update(**stored)
    row = CardPhotoCutout.objects.create(makerspace=w.space, requested_by=w.sm, source_key="card-photos/q",
                                         **{kind: card})
    revoked = {"member_card": {"revoked_at": timezone.now()}, "programme_card": {"status": "revoked"},
               "event_card": {"status": "revoked", "revoked_at": timezone.now()}}[kind]
    type(card).objects.filter(pk=card.pk).update(**revoked)
    called = []
    monkeypatch.setattr(cutouts, "cutout_on", lambda *_: True)
    monkeypatch.setattr(cutouts, "spec_for", _with_photo(cutouts.spec_for))
    monkeypatch.setattr(cutouts.provider, "resolve", lambda *_: object())
    monkeypatch.setattr(cutouts, "input_mime", lambda _data: "image/png")
    monkeypatch.setattr(cutouts.client, "remove_background", lambda *a: called.append(a))
    assert cutouts.run(row.pk) is None
    row.refresh_from_db()
    assert called == [] and (row.state, row.error_code) == ("failed", "card_revoked")


def _with_photo(real):
    from dataclasses import replace
    return lambda kind: replace(real(kind), photo_bytes=lambda _card: b"photo")
