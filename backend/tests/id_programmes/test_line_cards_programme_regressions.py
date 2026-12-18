from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.constants import PRIVATE_NO_STORE
from apps.id_programmes import cards, imports, invites, numbering, questions, services
from tests.card_designs.flow_cd_world import pair, send
from tests.id_programmes.test_flow_ip_public import _url
from tests.id_programmes.test_flow_ip_routes import _world


def test_csv_skipped_rows_keep_their_position_and_lookup_only_candidate_digests(monkeypatch):
    queryset = Mock()
    queryset.values_list.return_value = []
    query = Mock(return_value=queryset)
    monkeypatch.setattr(imports, "IdProgrammeCard", SimpleNamespace(objects=SimpleNamespace(filter=query)))
    programme = SimpleNamespace(form_schema=[])
    result = imports.preview(programme, "Name,Email\n\nNo,invalid\nYes,yes@example.test\n")
    assert (result["rows_total"], result["to_create"]) == (2, 1)
    assert result["skipped"] == [{"row": 3, "reason": "bad_email"}]
    query.assert_called_once_with(programme=programme, email_digest__in={cards.email_digest("yes@example.test")})


@pytest.mark.parametrize("value", [date.min, date.max])
def test_an_unrepresentable_fixed_date_is_a_typed_validation_error(value):
    with pytest.raises(ValidationError) as caught:
        services._clean({"validity_mode": "fixed_date", "valid_until": value})
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"valid_until": "invalid"})


def test_out_of_range_legacy_expiry_is_refused_instead_of_raising_overflow():
    programme = SimpleNamespace(validity_mode="fixed_date", valid_until=date.max,
                                makerspace=SimpleNamespace(timezone="UTC"))
    with pytest.raises(ValidationError) as caught:
        numbering.expiry_for(programme, timezone.now())
    assert (caught.value.status_code, caught.value.get_codes()) == (400, {"valid_until": "invalid"})


def test_invalid_question_email_and_prefix_are_refused():
    with pytest.raises(ValidationError) as bad_prefix:
        numbering.validate_prefix("AA\n")
    assert (bad_prefix.value.status_code, bad_prefix.value.get_codes()) == (400, {"id_prefix": "invalid"})
    with pytest.raises(ValidationError) as bad_answer:
        questions.validate_answers([{"key": "email", "label": "Email", "type": "email"}], {"email": "@"})
    assert (bad_answer.value.status_code, bad_answer.value.get_codes()) == (400, {"answers": "invalid"})


@pytest.mark.django_db
def test_programme_selection_treats_empty_as_empty():
    world = _world("audit-programme-empty")
    cards.decide(world.sm, world.prog, "approve", [world.card.pk])
    args = {"pk": world.prog.pk}
    response = send(world.sm, "admin-id-programme-card-jobs", args, {"kind": "zip", "card_ids": []})
    assert (response.status_code, response.data["targets"].code) == (400, "invalid")
    preview = send(world.sm, "admin-id-programme-card-job-preview", args, {"card_ids": []})
    assert pair(preview) == (200, None)
    assert preview.json()["total"] == 0
    assert preview["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_join_rechecks_that_the_programme_still_accepts_photos():
    world = _world("audit-programme-photo-mode")
    world.org.public_profile_enabled = True
    world.org.save(update_fields=["public_profile_enabled"])
    services.update(world.sm, world.prog, {"photo_mode": "none"})
    response = send(world.mem, "public-id-programme-join", _url(world),
                    {"photo_object_key": "card-photos/old-upload", "photo_consent": True})
    assert pair(response) == (400, "invalid")
    assert not world.prog.cards.filter(user=world.mem).exists()
    public = send(world.mem, "public-id-programme", _url(world), method="get")
    assert pair(public) == (200, None)
    assert public["Cache-Control"] == PRIVATE_NO_STORE


@pytest.mark.django_db
def test_rejected_invite_is_hidden_and_does_not_link():
    world = _world("audit-rejected-invite")
    world.mem.email_verified_at = timezone.now()
    world.mem.save(update_fields=["email_verified_at"])
    card = cards.add(world.sm, world.prog, name="Invitee", email=world.mem.email)
    card.invite_digest = invites._digest("valid-invite")
    card.save(update_fields=["invite_digest"])
    cards.decide(world.sm, world.prog, "reject", [card.pk], "Declined")
    response = send(world.mem, "member-id-programme-invite-accept", {}, {"card": card.pk, "invite": "valid-invite"})
    assert pair(response) == (404, "not_found")
    card.refresh_from_db()
    assert card.user_id is None


@pytest.mark.django_db
def test_deleting_unused_programme_releases_photo_storage():
    world = _world("audit-programme-delete-storage")
    world.card.photo_object_key = f"card-photos/{world.space.pk}/unused"
    world.card.photo_size_bytes = 80
    world.card.save(update_fields=["photo_object_key", "photo_size_bytes"])
    world.space.storage_bytes_used = 80
    world.space.save(update_fields=["storage_bytes_used"])
    response = send(world.sm, "admin-id-programme", {"pk": world.prog.pk}, method="delete")
    assert pair(response) == (204, None)
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == 0


@pytest.mark.django_db
def test_id_programme_list_counts_cards_by_status():
    world = _world("audit-programme-counts")
    cards.add(world.sm, world.prog, name="Second", email="other@example.test")
    cards.decide(world.sm, world.prog, "approve", [world.card.pk])
    response = send(world.sm, "admin-organization-id-programmes", {"organization_id": world.org.pk}, method="get")
    assert pair(response) == (200, None)
    assert response.json()[0]["counts"] == {"all": 2, "approved": 1, "pending": 1, "revoked": 0, "rejected": 0}


@pytest.mark.django_db
def test_a_masked_programme_email_is_not_searchable(monkeypatch):
    from apps.id_programmes import views_cards

    world = _world("audit-programme-masked-search")
    args = {"pk": world.prog.pk}
    lookup = {"search": world.card.email}
    allowed = send(world.sm, "admin-id-programme-cards", args, lookup, method="get")
    assert pair(allowed) == (200, None) and allowed.json()["count"] == 1
    monkeypatch.setattr(views_cards, "pii_visible", lambda *args: False)
    masked = send(world.sm, "admin-id-programme-cards", args, lookup, method="get")
    assert pair(masked) == (200, None) and masked.json()["count"] == 0
