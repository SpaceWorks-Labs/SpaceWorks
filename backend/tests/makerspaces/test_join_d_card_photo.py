"""JOIN-D: profile photo -> member card copy (own consent), optional staff approval gating print, reprint flag,
the Requests-hub `card_photo` source and scope refusals."""
from io import BytesIO

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from apps.accounts import profile_photo_storage as profile_photos
from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.makerspaces import member_card_photo_review as review
from apps.makerspaces import member_card_services, member_card_storage
from apps.makerspaces.models import (MakerspaceMembership, MemberCard, MemberUnit, MembershipRequest, MembershipUnit,
                                     StaffUnitScope)
from tests.accounts.account_factories import make_staff
from tests.makerspaces.test_membership_j1 import manager, member_role, space, user
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)

NEEDED = {"membership.units", "membership.unit_scoped_staff"}


def png(color=(10, 200, 10)):
    out = BytesIO()
    Image.new("RGB", (400, 500), color).save(out, format="PNG")
    return out.getvalue()


def switches(makerspace, *, on=(), off=()):
    makerspace.enabled_features = sorted((set(makerspace.enabled_features) - set(off)) | set(on))
    makerspace.save(update_fields=["enabled_features", "updated_at"])


@pytest.fixture
def world(monkeypatch):
    makerspace = space("join-d-space")
    switches(makerspace, on={"cards.profile_photo"} | NEEDED)
    boss = manager(makerspace, "join-d-manager")
    holder = user("join-d-holder")
    membership = MakerspaceMembership.objects.create(
        makerspace=makerspace, user=holder, assigned_role=member_role(makerspace), role="custom")
    card = member_card_services.issue_card(boss, membership)
    rows = {}
    monkeypatch.setattr(storage, "object_size", lambda key: len(rows[key]) if key in rows else None)
    monkeypatch.setattr(storage, "validate_evidence_object", lambda key: None)
    monkeypatch.setattr(storage, "delete_object", lambda key: rows.pop(key, None))
    monkeypatch.setattr(member_card_storage, "_read_upload", lambda key: rows.get(key))
    monkeypatch.setattr(member_card_storage, "_write_photo", lambda key, data: rows.update({key: data}))
    monkeypatch.setattr(member_card_storage, "_read_photo", lambda key: rows.get(key))
    monkeypatch.setattr(member_card_storage, "photo_url", lambda c, **_more: f"https://signed.test/{c.photo_object_key}" if c.photo_object_key else None)
    monkeypatch.setattr(member_card_storage, "_purge_stale_cutout", lambda c: rows.setdefault("_purged", []).append(c.pk))
    monkeypatch.setattr(profile_photos, "_read", lambda key: rows.get(key))
    monkeypatch.setattr(profile_photos, "_write", lambda key, data: rows.update({key: data}))
    monkeypatch.setattr(profile_photos, "photo_bytes", lambda photo: rows.get(photo.object_key) if photo else None)
    return makerspace, boss, holder, card, rows


def give_profile_photo(holder, rows, data=None, name="p"):
    key = f"{profile_photos.key_prefix(holder)}{name}"
    rows[storage.staging_key(key)] = data or png()
    return profile_photos.finalize(holder, object_key=key, consent=True)


def copy(holder, card, consent=True):
    return authenticated_client(holder).post(
        reverse("member-card-photo-from-profile", args=[card.makerspace_id]), {"consent": consent}, format="json")


def own_upload(holder, card, rows, name="own"):
    key = f"member-cards/{card.makerspace_id}/{name}"
    rows[storage.staging_key(key)] = png((200, 10, 10))
    client = authenticated_client(holder)
    return client.put(reverse("member-card-photo", args=[card.makerspace_id]),
                      {"object_key": key, "content_type": "image/png", "consent": True}, format="json")


# --- copy a profile photo onto the card (decision 11) ------------------------------------------------------------

def test_copy_needs_the_cards_own_consent_and_a_profile_photo(world):
    _, _, holder, card, rows = world
    assert copy(holder, card).status_code == 400  # no profile photo yet
    give_profile_photo(holder, rows)
    assert copy(holder, card, consent=False).status_code == 400
    card.refresh_from_db()
    assert card.photo_object_key == "" and card.photo_consent_at is None


def test_copy_gives_the_card_its_own_object_and_consent_and_never_links_back(world):
    makerspace, _, holder, card, rows = world
    profile = give_profile_photo(holder, rows)
    response = copy(holder, card)
    assert response.status_code == 200
    card.refresh_from_db()
    assert card.photo_object_key.startswith(f"member-cards/{makerspace.pk}/")
    assert card.photo_object_key != profile.object_key  # a COPY, not a shared object
    assert card.photo_consent_at and card.photo_consent_version == member_card_storage.PHOTO_CONSENT_VERSION
    assert rows[card.photo_object_key].startswith(b"\x89PNG")
    assert AuditLog.objects.filter(action="member_card.photo_updated", actor=holder).count() == 1
    # Removing the profile photo later never touches the card's copy.
    profile_photos.remove(holder)
    card.refresh_from_db()
    assert card.photo_object_key in rows and card.photo_object_key
    # And replacing the card photo purges the stale eraser cut-out (decision 344(a)): the seam fires on commit.
    give_profile_photo(holder, rows, png((1, 2, 3)), name="p2")  # a removed photo's key is never taken again
    assert copy(holder, card).status_code == 200
    assert rows["_purged"]


def test_copy_is_the_callers_own_card_only_and_off_when_the_switch_is_off(world):
    makerspace, _, holder, card, rows = world
    give_profile_photo(holder, rows)
    stranger = user("join-d-stranger")
    assert copy(stranger, card).status_code in (403, 404)
    card.refresh_from_db()
    assert card.photo_object_key == ""
    switches(makerspace, off={"cards.profile_photo"})
    assert copy(holder, card).status_code == 404


# --- optional staff approval gates printing (decision 12) -------------------------------------------------------

def test_without_the_switch_member_photos_go_straight_on_and_print(world):
    _, _, holder, card, rows = world
    assert own_upload(holder, card, rows).status_code == 200
    card.refresh_from_db()
    assert card.photo_review_state == "none" and not review.withheld(card)
    assert member_card_storage.photo_bytes(card)


def test_with_the_switch_a_member_photo_is_pending_and_never_printed(world):
    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    assert own_upload(holder, card, rows).status_code == 200
    card.refresh_from_db()
    assert card.photo_review_state == "pending" and card.photo_object_key
    assert member_card_storage.photo_bytes(card) is None  # the print/preview/eraser read is withheld
    assert member_card_storage.photo_url(card)  # the reviewer can still see it
    assert AuditLog.objects.filter(action="member_card.photo_submitted", actor=holder).exists()
    # Turning the switch off never prints an unreviewed photo.
    switches(makerspace, off={"cards.photo_approval"})
    card.refresh_from_db()
    assert member_card_storage.photo_bytes(card) is None
    # Staff approve it: now it prints.
    response = authenticated_client(boss).post(
        reverse("admin-member-card-photo-review", args=[card.pk]), {"decision": "approve"}, format="json")
    assert response.status_code == 200 and response.data["photo_review_state"] == "approved"
    card.refresh_from_db()
    assert member_card_storage.photo_bytes(card)
    assert AuditLog.objects.filter(action="member_card.photo_reviewed", actor=boss).count() == 1


def test_a_staff_supplied_photo_needs_no_review_even_with_the_switch_on(world):
    makerspace, boss, _, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    key = f"member-cards/{makerspace.pk}/staff"
    rows[storage.staging_key(key)] = png()
    member_card_storage.finalize_photo(boss, card, object_key=key, content_type="image/png", consent=True)
    card.refresh_from_db()
    assert card.photo_review_state == "none" and member_card_storage.photo_bytes(card)


@pytest.mark.parametrize(("decision", "mode"), [("approve", "KEY SHARE"), ("reject", "NO KEY UPDATE")])
def test_photo_decision_locks_the_makerspace_before_the_card(world, decision, mode):
    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={review.APPROVAL})
    uploaded = own_upload(holder, card, rows)
    assert (uploaded.status_code, uploaded.data.get("code")) == (200, None)
    card.refresh_from_db()
    with CaptureQueriesContext(connection) as queries:
        decided = review.decide(boss, card, decision, note="Photo is unclear")
    assert decided.photo_review_state == ("approved" if decision == "approve" else "rejected")
    locks = [query["sql"] for query in queries if " FOR " in query["sql"]]
    tenant_lock = next(i for i, sql in enumerate(locks) if 'FROM "makerspaces_makerspace"' in sql)
    card_lock = next(i for i, sql in enumerate(locks) if 'FROM "makerspaces_membercard"' in sql)
    assert f"FOR {mode}" in locks[tenant_lock]
    assert tenant_lock < card_lock


def test_reject_needs_a_note_removes_the_bytes_and_shows_the_note_to_the_holder(world):
    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    own_upload(holder, card, rows)
    card.refresh_from_db()
    key = card.photo_object_key
    url = reverse("admin-member-card-photo-review", args=[card.pk])
    client = authenticated_client(boss)
    assert client.post(url, {"decision": "reject"}, format="json").status_code == 400
    assert client.post(url, {"decision": "reject", "note": "Face not visible"}, format="json").status_code == 200
    card.refresh_from_db()
    assert (card.photo_review_state, card.photo_object_key, card.photo_review_note) == ("rejected", "", "Face not visible")
    assert key not in rows
    mine = authenticated_client(holder).get(reverse("member-card", args=[card.makerspace_id]))
    assert mine.data["photo_review_state"] == "rejected" and mine.data["photo_review_note"] == "Face not visible"
    # Only a PENDING photo can be decided.
    assert client.post(url, {"decision": "approve"}, format="json").status_code == 400
    # A note is scoped PII: never in the audit meta.
    assert "Face not visible" not in str(list(AuditLog.objects.filter(action="member_card.photo_reviewed").values("meta")))


# --- scope refusals ----------------------------------------------------------------------------------------------

def test_review_refuses_other_spaces_missing_action_and_out_of_unit_managers(world):
    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    own_upload(holder, card, rows)
    url = reverse("admin-member-card-photo-review", args=[card.pk])
    body = {"decision": "approve"}
    other = space("join-d-other-space")
    outsider = manager(other, "join-d-outsider")
    assert authenticated_client(outsider).post(url, body, format="json").status_code == 404  # cross-tenant
    assert authenticated_client(holder).post(url, body, format="json").status_code in (403, 404)  # no action
    # A unit-scoped manager: inside their unit they may decide, outside it the card does not exist for them.
    inside = MemberUnit.objects.create(makerspace=makerspace, name="Inside", slug="inside", code="IN", path="/IN/")
    outside = MemberUnit.objects.create(makerspace=makerspace, name="Outside", slug="outside", code="OUT", path="/OUT/")
    scoped = make_staff(makerspace, username="join-d-scoped", password="pw")
    staff_row = MakerspaceMembership.staff_tracks.get(makerspace=makerspace, user=scoped)
    StaffUnitScope.objects.create(makerspace=makerspace, membership=staff_row, unit=inside)
    MembershipUnit.objects.create(makerspace=makerspace, membership=card.membership, unit=outside)
    assert authenticated_client(scoped).post(url, body, format="json").status_code == 404
    card.refresh_from_db()
    assert card.photo_review_state == "pending"
    MembershipUnit.objects.filter(membership=card.membership).update(unit=inside)
    assert authenticated_client(scoped).post(url, body, format="json").status_code == 200


def test_hub_lists_pending_card_photos_only_when_on_and_only_in_scope(world):
    from apps.operations.requests_hub import SOURCES, available_sources
    from apps.operations.requests_hub.sources_card_photo import CARD_PHOTO
    makerspace, boss, holder, card, rows = world
    assert CARD_PHOTO in SOURCES
    own_upload(holder, card, rows)
    assert CARD_PHOTO not in available_sources(boss, makerspace)  # the switch is off
    switches(makerspace, on={"cards.photo_approval"})
    assert CARD_PHOTO in available_sources(boss, makerspace)
    assert CARD_PHOTO not in available_sources(holder, makerspace)  # a member holds no card action
    # Approval is off for the photo already uploaded before the switch: hand it to review via a fresh upload.
    assert own_upload(holder, card, rows, "own-again").status_code == 200  # an attached key is never used twice
    from django.utils import timezone
    queryset = CARD_PHOTO.queryset(boss, makerspace, timezone.now())
    assert [row.pk for row in queryset] == [card.pk]
    row = CARD_PHOTO.project(queryset[0], timezone.now())
    assert row["type"] == "card_photo" and row["status"] == "pending" and row["quick_actions"] == []
    other = space("join-d-hub-other")
    assert list(CARD_PHOTO.queryset(manager(other, "join-d-hub-outsider"), other, timezone.now())) == []


# --- reprint flag (decision 13) ----------------------------------------------------------------------------------

def test_a_photo_change_after_a_print_flags_reprint_and_a_print_clears_it_without_rotating_the_qr(world):
    makerspace, boss, holder, card, rows = world
    assert own_upload(holder, card, rows).status_code == 200
    card.refresh_from_db()
    assert card.photo_reprint_needed is False  # first photo on a never-printed card: nothing stale
    qr = member_card_services.active_qr(card)
    member_card_services.record_print(boss, [card])
    card.refresh_from_db()
    assert card.photo_reprint_needed is False
    rows[storage.staging_key(f"member-cards/{makerspace.pk}/second")] = png((9, 9, 9))
    member_card_storage.finalize_photo(holder, card, object_key=f"member-cards/{makerspace.pk}/second",
                                       content_type="image/png", consent=True)
    card.refresh_from_db()
    assert card.photo_reprint_needed is True and card.photo_reprint_marked_at
    assert member_card_services.active_qr(card).pk == qr.pk  # the QR is never rotated
    shown = authenticated_client(boss).get(reverse("admin-member-cards", args=[makerspace.pk]))
    assert shown.data["results"][0]["photo_reprint_needed"] is True
    member_card_services.record_print(boss, [card])
    card.refresh_from_db()
    assert card.photo_reprint_needed is False and card.photo_reprint_marked_at is None


def test_a_pending_photo_does_not_clear_reprint_and_removal_after_a_print_flags_it(world):
    makerspace, boss, holder, card, rows = world
    own_upload(holder, card, rows)
    member_card_services.record_print(boss, [card])
    switches(makerspace, on={"cards.photo_approval"})
    rows[storage.staging_key(f"member-cards/{makerspace.pk}/next")] = png((5, 5, 5))
    member_card_storage.finalize_photo(holder, card, object_key=f"member-cards/{makerspace.pk}/next",
                                       content_type="image/png", consent=True)
    member_card_services.record_print(boss, [card])  # the withheld photo was not on that print
    card.refresh_from_db()
    assert card.photo_review_state == "pending" and card.photo_reprint_needed is True
    response = authenticated_client(holder).delete(reverse("member-card-photo", args=[makerspace.pk]))
    assert response.status_code == 200
    card.refresh_from_db()
    assert card.photo_review_state == "none" and card.photo_reprint_needed is True  # printed face is now stale


def test_revoking_a_card_clears_the_review_and_reprint_columns(world):
    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    own_upload(holder, card, rows)
    member_card_services.revoke_card(boss, card, note="lost it")
    card = MemberCard.objects.get(pk=card.pk)
    assert (card.photo_review_state, card.photo_review_note, card.photo_reprint_needed) == ("none", "", False)
    assert card.photo_object_key == ""


# --- the join contract (a join photo that arrives after the card exists) ---------------------------------------

def test_card_designs_subscribes_to_the_join_contract_and_applies_a_late_join_photo(world, monkeypatch):
    from apps.makerspaces import join_contract
    from apps.card_designs import join_photo
    makerspace, _, holder, card, _ = world
    assert join_photo.on_form_completed in join_contract._subscribers[join_contract.HOOK_FORM_COMPLETED]
    assert join_photo.on_membership_activated in join_contract._subscribers[join_contract.HOOK_MEMBERSHIP_ACTIVATED]
    calls = []
    monkeypatch.setattr("apps.makerspaces.membership_join_fields.apply_join_photo_for_membership",
                        lambda membership_id, space_id: calls.append((membership_id, space_id)) or True)
    request = MembershipRequest.objects.create(makerspace=makerspace, user=holder, state="active",
                                               invite_email=holder.email)
    assert join_photo.on_form_completed(request) is True
    assert join_photo.on_membership_activated(card.membership) is True
    assert calls == [(card.membership_id, makerspace.pk)] * 2
    # A person with no membership in the space has nothing to apply to.
    stranger = MembershipRequest.objects.create(makerspace=makerspace, user=user("join-d-late-stranger"), state="active",
                                                invite_email="late@example.test")
    assert join_photo.on_form_completed(stranger) is False and len(calls) == 2


def test_photo_review_resolves_its_makerspace_for_a_native_staff_session(world):
    """D07-DEFECTS-593: the route was missing from the origin-scope card list, so a native staff token got
    403 'Makerspace target could not be resolved'. It now resolves like its sibling card routes."""
    from tests.modules.switch_matrix_object_helpers import client_for

    makerspace, boss, holder, card, rows = world
    switches(makerspace, on={"cards.photo_approval"})
    own_upload(holder, card, rows)
    url = reverse("admin-member-card-photo-review", args=[card.pk])
    response = client_for(boss, makerspace, True).post(url, {"decision": "approve"}, format="json")
    assert response.status_code == 200, response.content
    other = space("join-d-native-other")
    outsider = manager(other, "join-d-native-outsider")
    # A native token for another makerspace is refused at the target resolution (403/404), never served.
    assert client_for(outsider, other, True).post(url, {"decision": "approve"}, format="json").status_code in (403, 404)
