"""d15 S4: a member is told when "can refer" or "can verify" really changes, not when saved unchanged."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from apps.makerspaces import membership_verification, notifications_capability as notices


@pytest.mark.parametrize(("before", "value", "actor_id", "told"), [
    (False, True, 1, 1), (True, False, 1, 1), (True, True, 1, 0), (False, False, 1, 0), (False, True, 8, 0),
])
def test_only_a_real_change_is_told(monkeypatch, before, value, actor_id, told):
    membership = SimpleNamespace(pk=3, user_id=8, makerspace_id=1, status="active", can_refer=before, save=Mock())
    rows = MagicMock()
    rows.select_for_update.return_value.get.return_value = membership
    monkeypatch.setattr(membership_verification.MakerspaceMembership, "objects", rows)
    monkeypatch.setattr(membership_verification.transaction, "atomic", nullcontext)
    monkeypatch.setattr(membership_verification, "lock_makerspace", lambda *_, **__: SimpleNamespace(pk=1))
    monkeypatch.setattr(membership_verification, "require_module", Mock())
    monkeypatch.setattr(membership_verification.rbac, "can", lambda *_: True)
    monkeypatch.setattr(membership_verification.audit, "record", Mock())
    tell = Mock()
    monkeypatch.setattr(notices, "tell_changed", tell)

    membership_verification.set_can_refer(SimpleNamespace(pk=actor_id), membership, value)

    assert tell.call_count == told


@pytest.mark.parametrize(("field", "value", "words"), [
    ("can_refer", True, "can now refer"), ("can_refer", False, "no longer refer"),
    ("can_verify", True, "can now verify"), ("can_verify", False, "no longer verify"),
])
def test_the_sentence_says_what_changed(field, value, words):
    text = notices._sentence(field, value, SimpleNamespace(name="Rivera Lab"))

    assert words in text and "Rivera Lab" in text


@pytest.mark.django_db(transaction=True)
def test_the_member_hears_of_a_change_once_and_of_nothing_when_saved_unchanged():
    from apps.integrations.models import NotificationEnvelope
    from apps.makerspaces.models import MakerspaceMembership
    from tests.makerspaces.test_membership_j1 import manager, member_role, space, user

    place = space("d15-capability")
    staff, person = manager(place, "d15-cap-manager"), user("d15-cap-member")
    membership = MakerspaceMembership.objects.create(
        makerspace=place, user=person, assigned_role=member_role(place), status="active",
        can_refer=False)  # the column defaults to True, and saving the same value is not a change

    for value in (True, True, False):
        membership_verification.set_can_refer(staff, membership, value)

    assert NotificationEnvelope.objects.filter(event="member_capability_changed", recipient=person).count() == 2
