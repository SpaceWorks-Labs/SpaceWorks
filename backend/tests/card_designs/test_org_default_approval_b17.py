"""backend-B17 r2 F10: a space that left the organisation no longer approves its default member card."""
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.card_designs import approval, org_default
from apps.card_designs.models import CardDesign, CardDesignApproval


def test_approval_is_asked_of_the_spaces_owned_now(monkeypatch):
    asked = []

    def holds(actor, organization_id, action):
        asked.append((organization_id, str(action)))
        return False

    monkeypatch.setattr(org_default, "in_use_space_ids", lambda _organization_id: [2, 3])
    monkeypatch.setattr(org_default, "holds_everywhere", holds)
    monkeypatch.setattr(approval.rbac, "can", lambda *_: True)  # an approver of the row's own, departed space
    design = SimpleNamespace(domain="member_cards", organization_id=8, makerspace_id=1)
    assert approval.can_approve(object(), design) is False
    assert asked == [(8, "approve_card_designs")]


@pytest.mark.django_db
def test_the_departed_space_gets_404_and_the_remaining_ones_approve():
    from apps.card_designs.default_templates import default_document
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.l3_local.helpers import card_space, client, manager

    left, two, three = card_space("b17-left"), card_space("b17-two"), card_space("b17-three")
    organization = Organization.objects.create(name="Guild", slug="b17-guild")
    for space in (left, two, three):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    design = CardDesign.objects.create(makerspace=left, domain="member_cards", organization=organization,
                                       status="pending_approval", document=default_document("member_cards"))
    CardDesignApproval.objects.create(design=design, revision=design.revision)
    departed, remaining = manager(left), manager(two)
    assign_builtin_roles(remaining, three, "space_manager")
    OrganizationMakerspace.objects.filter(organization=organization, makerspace=left).delete()
    route = reverse("admin-card-design-approve", args=[design.pk])
    assert client(departed).post(route, {}, format="json").status_code == 404
    answer = client(remaining).post(route, {}, format="json")
    assert answer.status_code == 200, answer.content
