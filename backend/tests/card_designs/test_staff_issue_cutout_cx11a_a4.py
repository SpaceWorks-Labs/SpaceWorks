"""A4 issuance and background-removal routes retain cards, choices and originals."""
import pytest
from django.apps import apps
from django.utils import timezone

from tests.accounts.account_factories import make_staff
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.staff_cards"])
def test_single_and_bulk_staff_issue_keep_number_token_and_exact_issued_set(native, key):
    space, client, foreign, rows = world(native)
    apps.get_model("makerspaces", "MemberCardSettings").objects.update_or_create(
        makerspace=space, defaults={"public_verify": True})
    # Auto-issue is a separate policy: turn it off before admitting new staff so
    # these HTTP commands actually issue the cards rather than encountering one.
    from tests.modules.test_switch_matrix_objects_ev_support import disable
    disable(space, "membership.staff_cards_auto_issue")
    users = [make_staff(space, username="a4-issue-" + str(i), role_slug="technician", access_status="active") for i in range(4)]
    memberships = [apps.get_model("makerspaces", "MakerspaceMembership").staff_tracks.get(user=u, makerspace=space) for u in users]
    args = {"makerspace_id": space.pk}
    single, bulk = "admin-staff-cards", "admin-staff-cards-bulk-issue"
    issued = exact(send(client, single, args, {"membership_id": memberships[0].pk}), 201)
    bulk_result = exact(send(client, bulk, args, {"membership_ids": [memberships[1].pk]}))
    assert bulk_result["skipped"] == []
    assert len(bulk_result["issued"]) == 1
    card_model = apps.get_model("card_designs", "StaffCard")
    cards = [card_model.objects.get(pk=pk) for pk in (issued["id"], bulk_result["issued"][0]["id"])]
    assert [c.membership_id for c in cards] == [m.pk for m in memberships[:2]]
    assert cards[0].card_number != cards[1].card_number
    for card in cards:
        audit(space, "staff_card.issued", card)
        assert apps.get_model("card_designs", "CardVerifyToken").objects.filter(staff_card=card, retired_at__isnull=True).count() == 1
    bodies = [{"membership_id": memberships[2].pk}, {"membership_ids": [memberships[3].pk]}]
    def outsider():
        # 481/494/524: scoped staff-card manager authority; native binding is preserved.
        for name, body in zip((single, bulk), bodies, strict=True):
            with no_domain_writes():
                exact(send(foreign, name, args, body), 403 if native else 404,
                      "permission_denied" if native else "not_found")
    def restored():
        result = exact(send(client, single, args, bodies[0]), 201)
        assert card_model.objects.get(pk=result["id"]).membership_id == memberships[2].pk
        result = exact(send(client, bulk, args, bodies[1]))
        assert result["skipped"] == []
        assert [card_model.objects.get(pk=r["id"]).membership_id for r in result["issued"]] == [memberships[3].pk]
    off_restore(space, key, [lambda fresh: send(client, single, args, bodies[0]),
        lambda fresh: send(client, bulk, args, bodies[1]),
        lambda fresh: send(client, single, args, {"membership_id": memberships[0].pk}),
        lambda fresh: send(client, bulk, args, {"membership_ids": [memberships[1].pk]})],
        off=(404, "module_disabled" if key == "membership" else "feature_disabled"), outsider=outsider, restored=restored)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["membership", "membership.staff_cards", "cards.photo_cutout"])
def test_staff_cutout_post_get_patch_delete_retains_original_and_refuses_off_before_delete(native, key, monkeypatch):
    space, client, foreign, rows = world(native)
    staff_card = rows["staff_card"]
    member_card = apps.get_model("makerspaces", "MemberCard").objects.create(makerspace=space,
        membership=apps.get_model("makerspaces", "MakerspaceMembership").objects.get_or_create(
            makerspace=space, user=staff_card.membership.user, defaults={"status": "active",
            "assigned_role": apps.get_model("makerspaces", "MakerspaceRole").objects.get(makerspace=space, slug="member")})[0], card_number=991, photo_object_key=f"member-cards/{space.pk}/a4-original",
        photo_content_type="image/png", photo_size_bytes=128, photo_consent_at=timezone.now(), photo_consent_version="a4")
    provider = apps.get_model("card_designs", "PlatformImageAdapter")()
    provider.provider_url = "https://eraser.example.org"
    provider.set_secret("a4-secret-for-local-provider")
    provider.save()
    from apps.card_designs import cutouts
    monkeypatch.setattr(cutouts, "signed_url", lambda key: "https://storage.example/" + key)
    args, name = {"pk": staff_card.pk}, "admin-staff-card-photo-cutout"
    assert exact(send(client, name, args, {"consent": True}), 202)["state"] == "queued"
    cutout = apps.get_model("card_designs", "CardPhotoCutout").objects.get(member_card=member_card)
    assert cutout.source_key == member_card.photo_object_key
    audit(space, "card.photo_cutout_requested", cutout)
    # Retain an actual on-state DELETE and its audit before starting a new job.
    exact(send(client, name, args, method="delete"))
    assert not type(cutout).objects.filter(pk=cutout.pk).exists()
    audit(space, "card.photo_cutout_discarded", cutout)
    member_card.refresh_from_db()
    assert member_card.photo_object_key.endswith("a4-original")
    exact(send(client, name, args, {"consent": True}), 202)
    cutout = type(cutout).objects.get(member_card=member_card)
    audit(space, "card.photo_cutout_requested", cutout)
    # Seed the asynchronous provider result; HTTP choice/delete use their real services.
    type(cutout).objects.filter(pk=cutout.pk).update(state="done", cutout_key=f"card-cutouts/{space.pk}/a4",
                                                   content_type="image/png", size_bytes=64, finished_at=timezone.now())
    assert exact(send(client, name, args, {"use": "cutout"}, "patch"))["use"] == "cutout"
    cutout.refresh_from_db()
    assert cutout.use_cutout is True
    audit(space, "card.photo_cutout_choice", cutout)
    assert exact(send(client, name, args, method="get"))["state"] == "done"
    def outsider():
        for method, body in (("get", {}), ("post", {"consent": True}), ("patch", {"use": "original"}), ("delete", {})):
            with no_domain_writes():
                exact(send(foreign, name, args, body, method), 403 if native else 404,
                      "permission_denied" if native else "not_found")  # 481/494/524
    def restored():
        assert exact(send(client, name, args, method="get"))["use"] == "cutout"
        exact(send(client, name, args, {"use": "original"}, "patch"))
        exact(send(client, name, args, method="delete"))
        assert not type(cutout).objects.filter(pk=cutout.pk).exists()
        member_card.refresh_from_db()
        assert member_card.photo_object_key.endswith("a4-original")
        exact(send(client, name, args, {"consent": True}), 202)
    code = "not_found" if key == "cards.photo_cutout" else "module_disabled" if key == "membership" else "feature_disabled"
    off_restore(space, key, [lambda fresh, m=m, b=b: send(client, name, args, b, m) for m, b in (
        ("get", {}), ("post", {"consent": True}), ("patch", {"use": "original"}), ("delete", {}))],
        off=(404, code), outsider=outsider, restored=restored)
