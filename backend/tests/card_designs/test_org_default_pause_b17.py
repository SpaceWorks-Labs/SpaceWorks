"""backend-B17 r5 F3 (decision 2310): a superadmin pause moves the organisation's shared card design."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.card_designs import org_default_home
from apps.card_designs.models import CardDesign
from apps.makerspaces.models import Makerspace
from apps.space_controls import services_access


@pytest.mark.parametrize("call, state", [("suspend", "active"), ("unsuspend", "suspended")])
def test_pausing_and_unpausing_ask_the_shared_design_to_follow(monkeypatch, call, state):
    space = Mock(pk=4, lifecycle_state=state, archived_at=None, LifecycleState=Makerspace.LifecycleState)
    followed, locked = [], []
    monkeypatch.setattr(services_access, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(services_access, "control_context", nullcontext)
    monkeypatch.setattr(services_access, "require_platform_superadmin", lambda _actor: None)
    monkeypatch.setattr(services_access, "locked_space", lambda pk, *, in_use=None: locked.append((pk, in_use)) or space)
    monkeypatch.setattr(services_access, "locked_state", lambda _space: Mock(read_only_at=None))
    monkeypatch.setattr(services_access, "audit", Mock())
    monkeypatch.setattr(services_access, "notifications", Mock())
    monkeypatch.setattr("apps.space_controls.held_mail.release_held_mail", lambda _pk: None)
    monkeypatch.setattr(org_default_home, "follow_space_use",
                        lambda actor, pk: followed.append((actor, pk, space.lifecycle_state)))

    getattr(services_access, call)(*("root", 4, "safety checks first")[:3 if call == "suspend" else 2])

    after = "suspended" if call == "suspend" else "active"
    assert followed == [("root", 4, after)]
    assert locked == [(4, call == "unsuspend")]  # so the card's other space is locked with this one


def test_a_move_that_fails_does_not_undo_the_pause(monkeypatch):
    space = Mock(pk=4, lifecycle_state="active", archived_at=None, LifecycleState=Makerspace.LifecycleState)
    audit = Mock()
    monkeypatch.setattr(services_access, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(services_access, "control_context", nullcontext)
    monkeypatch.setattr(services_access, "require_platform_superadmin", lambda _actor: None)
    monkeypatch.setattr(services_access, "locked_space", lambda _pk, *, in_use=None: space)
    monkeypatch.setattr(services_access, "locked_state", lambda _space: Mock(read_only_at=None))
    monkeypatch.setattr(services_access, "audit", audit)
    monkeypatch.setattr(services_access, "notifications", Mock())
    monkeypatch.setattr(org_default_home, "follow_space_use",
                        Mock(side_effect=org_default_home.DesignFilesUnavailable))

    assert services_access.suspend("root", 4, "safety checks first") is space

    assert space.lifecycle_state == Makerspace.LifecycleState.SUSPENDED
    assert audit.record.call_args.args[:2] == ("root", "card_design.org_default_move_failed")


@pytest.mark.django_db
def test_pausing_the_holder_moves_the_design_and_its_manager_opens_it():
    from apps.accounts.models import User
    from apps.card_designs.default_templates import default_document
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.l3_local.helpers import card_space, client, manager

    held, other = card_space("b17-pause-held"), card_space("b17-pause-other")
    organization = Organization.objects.create(name="Guild", slug="b17-pause-guild")
    for space in (held, other):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    design = CardDesign.objects.create(makerspace=held, domain="member_cards", organization=organization,
                                       document=default_document("member_cards"))
    root = User.objects.create_superuser("b17-pause-root", email="p@example.test", password="pw-long-1")

    services_access.suspend(root, held.pk, "safety checks first")

    design.refresh_from_db()
    assert design.makerspace_id == other.pk
    assert client(manager(other)).get(reverse("admin-card-design", args=[design.pk])).status_code == 200
    services_access.unsuspend(root, held.pk)
    design.refresh_from_db()
    assert design.makerspace_id == other.pk
