"""D04 card render coverage and private photo-batch expiry (decision 1396)."""
from unittest.mock import Mock

import pytest

from tests.census.ad_common_census_D04 import DAY, edges, freeze
from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import key


def community_member(world, label):
    from apps.accounts.models import User
    from tests.fixed_roles.helpers import assign_builtin_roles

    username = f"{world.space.slug}-{label.lower().replace(' ', '-')}"
    user = User.objects.create_user(username=username, email=f"{username}@example.test")
    return assign_builtin_roles(user, world.space, "member")


def member_card(world, label, number):
    from apps.makerspaces.models import MemberCard

    membership = community_member(world, label)
    return MemberCard.objects.create(makerspace=world.space, membership=membership,
                                     card_number=number, printed_name=label)


def member_terms(invoke, case, patch):
    from apps.makerspaces.models import MembershipPlan, MembershipTerm

    world = seed_world(case.now)
    end = case.bounds[1]
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Census", interval="monthly")
    expiring = member_card(world, "Expiring", 1)
    starting = member_card(world, "Starting", 2)
    open_ended = member_card(world, "Open", 3)
    # The expiring holder is already past paid coverage, but the stored grace still counts.
    grace = MembershipTerm.objects.create(membership=expiring.membership, plan=plan,
                                          starts_at=end - 3 * DAY, ends_at=end - DAY, grace_until=end)
    short = MembershipTerm.objects.create(membership=starting.membership, plan=plan,
                                          starts_at=end - DAY, ends_at=end + DAY)
    long = MembershipTerm.objects.create(membership=starting.membership, plan=plan,
                                         starts_at=end, ends_at=end + 2 * DAY)
    cards = [expiring, starting, open_ended]
    expected = [
        [("current", grace.pk), ("current", short.pk), ("open", None)],
        [("ended", None), ("current", long.pk), ("open", None)],
        [("ended", None), ("current", long.pk), ("open", None)],
    ]
    for at, want in zip(edges(case), expected, strict=True):
        freeze(patch, at)
        invoke(cards)
        states = [card.membership._render_term_state for card in cards]
        assert [(state, term.pk if term else None) for state, term in states] == want, at


def photo_batch(world, end):
    from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem

    card = member_card(world, "Holder", 1)
    batch = CardPhotoBatch.objects.create(
        makerspace=world.space, kind="member_card", created_by=world.actor,
        holders_consented=True, expires_at=end, file_count=1,
    )
    item = CardPhotoBatchItem.objects.create(
        batch=batch, position=0, filename="holder.png", file_key=f"card-photo-batches/{batch.pk}/holder",
        holder_id=card.pk, decision="apply",
    )
    return batch, item


def batch_audits(batch, action):
    from apps.audit.models import AuditLog

    return AuditLog.objects.filter(makerspace_id=batch.makerspace_id, action=action,
                                   target_type="card_designs.cardphotobatch", target_id=str(batch.pk))


def batch_expired(refusal):
    assert refusal.status_code == 400
    assert refusal.get_codes() == {"detail": "invalid"}
    assert refusal.detail == {"detail": "This batch is no longer open."}


def review_photos(invoke, case, patch):
    from apps.card_designs import photo_batch as service

    world = seed_world(case.now)
    end = case.bounds[1]
    batch, item = photo_batch(world, end)
    sign = Mock(return_value="signed thumbnail")
    patch.setattr(service, "signed_url", sign)
    for at, open_now in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        sign.reset_mock()
        review = invoke(batch, world.space, None)
        assert (review["id"], review["state"], review["expires_at"]) == (batch.pk, "draft", end)
        assert [(row["id"], row["status"], row["thumbnail_url"]) for row in review["items"]] == [
            (item.pk, "matched", "signed thumbnail" if open_now else ""),
        ], at
        if open_now:
            sign.assert_called_once_with(item.file_key)
        else:
            sign.assert_not_called()


def choose_photo(invoke, case, patch):
    from rest_framework.exceptions import ValidationError

    world = seed_world(case.now)
    batch, item = photo_batch(world, case.bounds[1])
    audits = batch_audits(batch, "card_photo_batch.item_chosen")
    for at, open_now in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if open_now:
            chosen = invoke(batch, world.space, None, item.pk, decision="skip", actor=world.actor)
            assert (chosen.pk, chosen.decision) == (item.pk, "skip")
        else:
            with pytest.raises(ValidationError) as refusal:
                invoke(batch, world.space, None, item.pk, decision="apply", actor=world.actor)
            batch_expired(refusal.value)
        item.refresh_from_db()
        assert (item.decision, item.state) == ("skip", "pending"), at
        assert list(audits.values_list("actor_id", "meta")) == [
            (world.actor.pk, {"batch_id": batch.pk, "item_id": item.pk,
                              "holder_id": item.holder_id, "decision": "skip"}),
        ], at


def apply_photos(invoke, case, patch):
    from django.test import TestCase
    from rest_framework.exceptions import ValidationError

    from apps.card_designs.models_cutout import CardPhotoBatchItem
    from apps.card_designs.tasks import process_photo_batch

    world = seed_world(case.now)
    live, item = photo_batch(world, case.bounds[1])
    # Keep a separate DRAFT batch for both expiry probes so neither can fail on state alone.
    expired = type(live).objects.create(makerspace=world.space, kind=live.kind,
                                        created_by=world.actor, holders_consented=True,
                                        expires_at=live.expires_at, file_count=1)
    CardPhotoBatchItem.objects.create(batch=expired, position=0, filename="other.png", holder_id=item.holder_id)
    schedule = Mock()
    patch.setattr(process_photo_batch, "delay", schedule)
    for at, batch, open_now in zip(edges(case), (live, expired, expired), (True, False, False), strict=True):
        freeze(patch, at)
        schedule.reset_mock()
        audits = batch_audits(batch, "card_photo_batch.applied")
        with TestCase.captureOnCommitCallbacks(execute=True):
            if open_now:
                applied = invoke(world.actor, batch, world.space)
                assert (applied.pk, applied.state) == (batch.pk, "applying")
                assert list(audits.values_list("meta", flat=True)) == [
                    {"batch_id": batch.pk, "holder_kind": "member_card", "count": 1},
                ]
            else:
                with pytest.raises(ValidationError) as refusal:
                    invoke(world.actor, batch, world.space)
                batch_expired(refusal.value)
                assert not audits.exists()
        if open_now:
            schedule.assert_called_once_with(batch.pk)
        else:
            schedule.assert_not_called()
        batch.refresh_from_db()
        assert batch.state == ("applying" if open_now else "draft"), at


_WITNESSES = (
    ("card_designs.batch_cards", "_members", member_terms),
    ("card_designs.photo_batch", "review", review_photos),
    ("card_designs.photo_batch", "choose", choose_photo),
    ("card_designs.photo_batch", "apply", apply_photos),
)
CASES = {key(module, name): callable_case(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)
