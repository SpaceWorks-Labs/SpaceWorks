"""backend-B17 r3 F1 (decision 2285): the organisation's default card lives in the first space it owns now."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.card_designs import org_default_home
from apps.card_designs.models import CardDesign, CardDesignAsset, CardDesignApproval
from apps.organizations.models import Organization, OrganizationMakerspace
from tests.fixed_roles.helpers import assign_builtin_roles
from tests.l3_local.helpers import card_space, client, manager


def test_a_renamed_picture_is_rewritten_everywhere_in_the_document():
    document = {"front": {"background": {"asset_id": "aa"}, "layers": [{"asset_id": "aa"}, {"asset_id": "bb"}]}}
    moved = org_default_home._rewrite(document, {"aa": "cc"})
    assert moved["front"]["background"]["asset_id"] == "cc"
    assert [row["asset_id"] for row in moved["front"]["layers"]] == ["cc", "bb"]
    assert org_default_home._rewrite(None, {"aa": "cc"}) is None


@pytest.mark.django_db
def test_unlinking_the_home_space_moves_the_design_to_the_remaining_one():
    from apps.accounts.models import User

    one, two = card_space("b17-home"), card_space("b17-next")
    organization = Organization.objects.create(name="Guild", slug="b17-home-guild")
    for space in (one, two):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    remaining = manager(one)
    assign_builtin_roles(remaining, two, "space_manager")
    route = reverse("admin-organization-member-card-design", args=[organization.pk])
    made = client(remaining).post(route, {}, format="json")
    assert made.status_code in (200, 201), made.content
    design = CardDesign.objects.get(organization=organization)
    assert design.makerspace_id == one.pk

    root = User.objects.create_superuser("b17-home-root", email="h@example.test", password="pw-long-1")
    from apps.organizations.services_console import change_link
    change_link(root, organization.pk, one.pk)
    one.enabled_modules = [name for name in one.enabled_modules if name != "membership"]
    one.save(update_fields=["enabled_modules", "updated_at"])

    design.refresh_from_db()
    assert design.makerspace_id == two.pk
    assert AuditLog.objects.filter(action="card_design.org_default_moved", makerspace=two).count() == 1
    assert client(remaining).get(reverse("admin-card-design", args=[design.pk])).status_code == 200
    again = client(remaining).post(route, {}, format="json")
    assert again.status_code == 200, again.content
    CardDesignApproval.objects.create(design=design, revision=design.revision)
    CardDesign.objects.filter(pk=design.pk).update(status="pending_approval")
    answer = client(remaining).post(reverse("admin-card-design-approve", args=[design.pk]), {}, format="json")
    assert answer.status_code == 200, answer.content


@pytest.mark.django_db
def test_a_linked_lower_space_gets_the_row_and_creating_again_is_not_an_error():
    low, high = card_space("b17-low"), card_space("b17-high")
    organization = Organization.objects.create(name="Guild", slug="b17-low-guild")
    OrganizationMakerspace.objects.create(organization=organization, makerspace=high, relationship="owner")
    actor = manager(high)
    assign_builtin_roles(actor, low, "space_manager")
    route = reverse("admin-organization-member-card-design", args=[organization.pk])
    assert client(actor).post(route, {}, format="json").status_code in (200, 201)
    OrganizationMakerspace.objects.create(organization=organization, makerspace=low, relationship="owner")
    answer = client(actor).post(route, {}, format="json")
    assert answer.status_code == 200, answer.content
    assert CardDesign.objects.get(organization=organization).makerspace_id == low.pk
