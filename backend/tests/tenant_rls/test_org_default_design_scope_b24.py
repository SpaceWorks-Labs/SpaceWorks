"""backend-B24 r2 F2 (decision 2249): the organisation's default card design needs card management in EVERY owned
space, counted over all of them. A request on the design is bound to the one space that stores it, so counting the
visible spaces let a manager of that space change the cards of the others."""
from types import SimpleNamespace

import pytest
from django.db import transaction
from django.urls import reverse

from apps.card_designs import org_default
from apps.tenant_rls.context import current, tenant_context


def test_the_question_is_asked_under_every_owned_space(monkeypatch):
    seen = []

    def scoped(actor, action, queryset, field='makerspace_id'):
        seen.append(current().scope)
        return SimpleNamespace(count=lambda: actor)

    monkeypatch.setattr(org_default, "in_use_space_ids", lambda organization_id: [1, 2])
    monkeypatch.setattr(org_default.rbac, "scope_by_action", scoped)
    with tenant_context(1):
        assert org_default.can_manage(1, 8) is False  # one of the two owned spaces
        assert org_default.can_manage(2, 8) is True
        assert current().scope == {1}
    assert seen == [{1, 2}, {1, 2}]


def test_the_owned_spaces_are_read_outside_the_binding(monkeypatch):
    from apps.organizations.models import OrganizationMakerspace
    seen = []

    class Rows:
        def filter(self, **_):
            return self

        order_by = values_list = lambda self, *_, **__: self

        def __iter__(self):
            seen.append(current())
            return iter([1, 2])

    monkeypatch.setattr(OrganizationMakerspace, "objects", Rows())
    with tenant_context(1):
        assert org_default.owned_space_ids(8) == [1, 2]
        assert current().scope == {1}
    assert seen == [None]


@pytest.fixture
def shared(probe):
    from apps.card_designs.default_templates import default_document
    from apps.card_designs.models import CardDesign
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.l3_local.helpers import card_space
    one, two = card_space("b24-one"), card_space("b24-two")
    organization = Organization.objects.create(name="Guild", slug="b24-guild")
    for space in (one, two):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    design = CardDesign.objects.create(makerspace=one, domain="member_cards", organization=organization,
                                       document=default_document("member_cards"))
    return one, two, design


def _answers(actor, design):
    """Read, save and publish by the design's id, as its editor does."""
    from tests.l3_local.helpers import client
    caller, detail = client(actor), reverse("admin-card-design", args=[design.pk])
    read = caller.get(detail)
    saved = caller.put(detail, {"document": design.document, "revision": design.revision, "name": "Changed"},
                       format="json")
    published = caller.post(reverse("admin-card-design-publish", args=[design.pk]), {}, format="json")
    return read, saved, published


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("in_transaction", [False, True])
def test_a_manager_of_one_owned_space_cannot_change_the_shared_design(shared, in_transaction):
    from tests.l3_local.helpers import manager
    one, _two, design = shared
    actor = manager(one)
    if in_transaction:
        with transaction.atomic():
            read, saved, published = _answers(actor, design)
    else:
        read, saved, published = _answers(actor, design)
    # Managing or approving it takes every owned space, so there is nothing here for them, not even a look.
    assert (read.status_code, saved.status_code, published.status_code) == (403, 403, 403)
    design.refresh_from_db()
    assert (design.name, design.published_document) == ("", None)


def _waiting(actor, space):
    """The shared designs the requests list of this space offers the actor."""
    from django.utils import timezone

    from apps.operations.requests_hub.sources_people import CARD_DESIGN
    with tenant_context(space.pk), transaction.atomic():
        return [row.pk for row in CARD_DESIGN.queryset(actor, space, timezone.now())]


@pytest.mark.django_db(transaction=True)
def test_the_requests_list_leaves_out_a_design_the_reader_cannot_open(shared):
    from tests.l3_local.helpers import manager
    one, _two, design = shared
    own = type(design).objects.create(makerspace=one, domain="member_cards", document=design.document,
                                      status="pending_approval")
    type(design).objects.filter(pk=design.pk).update(status="pending_approval")
    assert _waiting(manager(one), one) == [own.pk]


@pytest.mark.django_db(transaction=True)
def test_a_manager_of_every_owned_space_changes_and_publishes_it(shared):
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.l3_local.helpers import manager
    one, two, design = shared
    actor = manager(one)
    assign_builtin_roles(actor, two, "space_manager")
    design.status = "pending_approval"
    design.save(update_fields=["status"])
    assert _waiting(actor, one) == [design.pk]
    type(design).objects.filter(pk=design.pk).update(status="draft")
    design.refresh_from_db()
    read, saved, published = _answers(actor, design)
    assert (read.status_code, saved.status_code, published.status_code) == (200, 200, 200), saved.content
    assert read.json()["can_edit"] is True
    with tenant_context(one.pk), transaction.atomic():
        assert type(design).objects.get(pk=design.pk).name == "Changed"
        assert org_default.can_manage(actor, design.organization_id)
        assert current().scope == {one.pk}
