import pytest

from apps.card_designs import staff_card_services
from apps.makerspaces.models import MakerspaceMembership
from tests.card_designs.flow_cd_world import build, send


@pytest.mark.django_db
def test_staff_list_distinguishes_an_absent_card_from_a_live_one():
    world = build("staff-card-state-filter")
    active_staff = MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=world.sm)
    without_card = MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=world.inv)
    staff_card_services.issue(world.sm, active_staff)
    for state, expected in (("live", {active_staff.pk}), ("none", {without_card.pk})):
        response = send(world.sm, "admin-staff-cards", {"makerspace_id": world.space.pk},
                        {"card": state}, method="get")
        assert response.status_code == 200
        assert {row["membership_id"] for row in response.json()["results"]} == expected


@pytest.mark.django_db
def test_staff_bulk_and_preview_preserve_an_explicit_empty_selection():
    world = build("staff-card-empty-selection")
    membership = MakerspaceMembership.staff_tracks.get(makerspace=world.space, user=world.sm)
    staff_card_services.issue(world.sm, membership)
    response = send(world.sm, "admin-staff-card-jobs", {"makerspace_id": world.space.pk},
                    {"kind": "zip", "card_ids": []})
    assert (response.status_code, response.data["targets"].code) == (400, "invalid")
    preview = send(world.sm, "admin-staff-card-job-preview", {"makerspace_id": world.space.pk}, {"card_ids": []})
    assert preview.status_code == 200
    assert preview.json()["total"] == 0


@pytest.mark.django_db
def test_a_superadmin_without_a_pii_window_sees_no_staff_names_and_cannot_search_them():
    """aud-security F7."""
    from apps.accounts.pii_presentation import MASK
    from tests.return_helpers import make_user
    world = build("staff-card-masked")
    root = make_user("staff-card-root", role="superadmin", access_status="active", is_staff=True, is_superuser=True)
    kwargs = {"makerspace_id": world.space.pk}
    rows = send(root, "admin-staff-cards", kwargs, {}, method="get").json()["results"]
    assert rows and {row["name"] for row in rows} == {MASK}
    name = send(world.sm, "admin-staff-cards", kwargs, {}, method="get").json()["results"][0]["name"]
    assert name != MASK
    assert send(root, "admin-staff-cards", kwargs, {"q": name}, method="get").json()["count"] == 0
