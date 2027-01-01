from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.accounts.pii_presentation import MASK
from apps.evidence import storage
from apps.makerspaces import member_card_photo_review, member_card_storage, member_card_templates, member_card_views
from apps.makerspaces import member_card_admin_views_l3, member_card_services, member_unit_assign
from apps.makerspaces.models import MakerspaceMembership, MemberCard
from apps.makerspaces.models_member_units import StaffUnitScope
from tests.card_designs.flow_cd_world import pair, rich_world, send
from tests.l3_local.helpers import issue, manager, member
from tests.makerspaces.test_member_card_photo_lifecycle import jpeg_with_exif, objects, photo_card
from tests.parity_0120.o_b1.helpers import tree, units_space
from tests.return_helpers import authenticated_client


@pytest.mark.django_db
def test_platform_card_prints_require_pii_window(monkeypatch):
    world = rich_world("line-spaces-card-pii")
    root = User.objects.create_superuser("line-spaces-card-root", email="root@example.test", password="strong-password")
    render = Mock()
    monkeypatch.setattr("apps.card_designs.cards.render", render)
    world.mc.photo_review_note = "Private photo review note"
    world.mc.save(update_fields=["photo_review_note"])
    assert pair(send(root, "admin-member-card-print", {"pk": world.mc.pk})) == (403, "pii_access_required")
    assert pair(send(root, "admin-member-cards-sheet", {"makerspace_id": world.space.pk})) == (403, "pii_access_required")
    assert pair(send(root, "admin-member-card-photo-review", {"pk": world.mc.pk}, method="get")) == (403, "pii_access_required")
    cards = send(root, "admin-member-cards", {"makerspace_id": world.space.pk}, method="get")
    assert pair(cards) == (200, None)
    listed = next(row for row in cards.json()["results"] if row["id"] == world.mc.pk)
    assert listed["photo_review_note"] == MASK
    render.assert_not_called()


@pytest.mark.django_db
def test_print_scope_matches_job_scope_and_empty_selection_stays_empty(monkeypatch):
    space, boss = units_space("line-spaces-card-units")
    actor = manager(space, "line-spaces-card-scoped")
    south, kochi, north = tree(boss, space)
    inside = member(space, "line-spaces-card-inside")[1]
    outside = member(space, "line-spaces-card-outside")[1]
    member_unit_assign.assign_member_unit(boss, inside, kochi.pk)
    member_unit_assign.assign_member_unit(boss, outside, north.pk)
    inside_card, outside_card = [issue(space, holder, by=boss) for holder in (inside, outside)]
    StaffUnitScope.objects.create(makerspace=space, unit=south, membership=MakerspaceMembership.staff_tracks.get(
        makerspace=space, user=actor))
    args = {"makerspace_id": space.pk}
    render = Mock()
    monkeypatch.setattr("apps.card_designs.cards.document_with_artwork_scope", render)
    response = send(actor, "admin-member-cards", args, method="get")
    assert pair(response) == (200, None)
    assert [row["id"] for row in response.json()["results"]] == [inside_card.pk]
    assert pair(send(actor, "admin-member-card-print", {"pk": outside_card.pk})) == (404, "not_found")
    assert pair(send(actor, "admin-member-card-download", {"pk": outside_card.pk}, method="get")) == (404, "not_found")
    outside_qr = member_card_services.active_qr(outside_card)
    assert pair(send(actor, "admin-member-card-resolve", args, {"payload": outside_qr.payload})) == (404, "not_found")
    for selection in ([], [outside_card.pk]):
        assert pair(send(actor, "admin-member-cards-sheet", args, {"card_ids": selection})) == (400, "invalid")
    render.assert_not_called()


@pytest.mark.django_db
def test_detached_card_reissue_refuses_cleanly(photo_card):
    boss, card = photo_card
    MemberCard.objects.filter(pk=card.pk).update(membership=None, revoked_at=timezone.now())
    assert pair(send(boss, "admin-member-card-reissue", {"pk": card.pk}, {"reason": "lost"})) == (403, "permission_denied")


@pytest.mark.django_db
def test_card_settings_write_rechecks_membership_module(photo_card, monkeypatch):
    actor, card = photo_card
    real_lock = member_card_admin_views_l3.lock_makerspace

    def lock_after_switch_off(*args, **kwargs):
        locked = real_lock(*args, **kwargs)
        locked.enabled_modules = [key for key in locked.enabled_modules if key != "membership"]
        return locked

    monkeypatch.setattr(member_card_admin_views_l3, "lock_makerspace", lock_after_switch_off)
    response = send(actor, "admin-member-card-settings", {"makerspace_id": card.makerspace_id},
                    {"auto_issue": True}, method="put")
    assert pair(response) == (404, "module_disabled")


@pytest.mark.django_db
def test_name_write_rechecks_card_after_tenant_lock(photo_card, monkeypatch):
    _, card = photo_card
    real_lock = member_card_views.require_module_locked

    def lock_after_revocation(*args):
        locked = real_lock(*args)  # the card was read before this lock; it is revoked by the time the lock is held
        MemberCard.objects.filter(pk=card.pk).update(revoked_at=timezone.now(), printed_name="")
        return locked

    monkeypatch.setattr(member_card_views, "require_module_locked", lock_after_revocation)
    result = authenticated_client(card.membership.user).patch(
        reverse("member-card", args=[card.makerspace_id]), {"printed_name": "Replacement"}, format="json")
    assert pair(result) == (404, "not_found")
    card.refresh_from_db()
    assert card.printed_name == ""


@pytest.mark.django_db
def test_uploaded_photo_key_cannot_be_attached_twice(photo_card, objects):
    _, card = photo_card
    key = f"member-cards/{card.makerspace_id}/single-attach"
    staging = storage.staging_key(key)
    objects[staging] = jpeg_with_exif()
    client = authenticated_client(card.membership.user)
    url = reverse("member-card-photo", args=[card.makerspace_id])
    payload = {"object_key": key, "content_type": "image/jpeg", "consent": True}
    assert pair(client.put(url, payload, format="json")) == (200, None)
    final = objects[key]
    objects[staging] = jpeg_with_exif((500, 400))
    response = client.put(url, payload, format="json")
    assert (response.status_code, response.data["object_key"].code) == (400, "invalid")
    assert objects[key] == final


@pytest.mark.django_db
def test_pending_photo_available_only_to_review_and_failed_delete_keeps_charge(monkeypatch,
                                                                              django_capture_on_commit_callbacks):
    card = SimpleNamespace(photo_object_key="private/card", photo_review_state="pending")
    sign = Mock(return_value="https://storage.test/photo")
    release = Mock()
    monkeypatch.setattr(storage, "presigned_get_url", sign)
    delete = Mock(return_value=False)
    monkeypatch.setattr(storage, "delete_object", delete)
    monkeypatch.setattr(member_card_storage, "free_storage", release)
    assert member_card_storage.photo_url(card) is None
    sign.assert_not_called()
    assert member_card_storage.photo_url(card, allow_pending=True) == "https://storage.test/photo"
    # The quota is returned with the row change (S4 locks); the bytes go after the commit, and the
    # released-file receipt lets the sweep retry a delete that failed.
    with django_capture_on_commit_callbacks(execute=True):
        member_card_storage._release(None, card.photo_object_key, 10)
        release.assert_called_once_with(None, 10)
        delete.assert_not_called()
    delete.assert_called_once_with(card.photo_object_key)


@pytest.mark.django_db
def test_unknown_photo_decision_cannot_reject_a_photo(photo_card):
    actor, card = photo_card
    with pytest.raises(ValidationError) as refusal:
        member_card_photo_review.decide(actor, card, "unexpected", "Valid note")
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, {"decision": "invalid"})


@pytest.mark.parametrize("key, value", [("card_width_mm", 0), ("gap_mm", float("inf")), ("page", [])])
def test_card_template_rejects_unusable_layout(key, value):
    with pytest.raises(ValidationError) as refusal:
        member_card_templates.normalize_template({key: value})
    assert (refusal.value.status_code, refusal.value.get_codes()) == (400, {key: "invalid"})
