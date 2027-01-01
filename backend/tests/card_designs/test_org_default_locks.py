"""Two space rows for a move of an organisation's default card: by PK and strong enough from the start.

On PostgreSQL the suite's lock order guard fails a test that takes a lower space row after a higher one, or that
raises a row's lock later. The default card sits in the space with the HIGHER id in every walk here.
"""
from contextlib import nullcontext

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.card_designs import org_default_locks as locks
from apps.card_designs.models import CardDesign
from apps.makerspaces.models import Makerspace
from apps.organizations.models import Organization, OrganizationMakerspace


@pytest.fixture
def taken(monkeypatch):
    order = []
    monkeypatch.setattr(locks, "bind", lambda _binding: nullcontext())
    monkeypatch.setattr(locks, "enter_pii_fence", lambda ids: order.append(("fence", ids)))
    monkeypatch.setattr(locks, "lock_makerspace_rows",
                        lambda ids, *, role, no_key, pii_tenants: order.append((*ids, "no_key" if no_key else "update")) or ())
    monkeypatch.setattr(locks, "owner_organization_id", lambda _space: 8)
    return order


def _state(monkeypatch, *, holder, in_use):
    monkeypatch.setattr(locks, "_holder", lambda _organization: holder)
    monkeypatch.setattr(locks, "in_use_space_ids", lambda _organization: in_use)


def test_closing_the_holder_takes_the_lower_new_home_first(monkeypatch, taken):
    _state(monkeypatch, holder=9, in_use=[4, 9])
    locks.lock_for_use_change(9, in_use=False)
    assert taken == [("fence", (9,)), (4, "no_key"), (9, "update")]


def test_a_space_that_comes_back_is_locked_with_the_closed_holder(monkeypatch, taken):
    _state(monkeypatch, holder=3, in_use=[])
    locks.lock_for_use_change(5, in_use=True)
    assert taken == [("fence", (5,)), (3, "no_key"), (5, "update")]


@pytest.mark.parametrize("holder, in_use", [(None, [4, 9]), (4, [4, 9])], ids=["no-card", "holder-stays"])
def test_no_other_space_is_locked_when_nothing_moves(monkeypatch, taken, holder, in_use):
    _state(monkeypatch, holder=holder, in_use=in_use)
    locks.lock_for_use_change(9, in_use=False)
    assert taken == []


def test_unlinking_takes_the_changed_space_the_holder_and_the_new_home_by_id(monkeypatch, taken):
    _state(monkeypatch, holder=7, in_use=[2, 7, 9])
    locks.lock_for_link_change(8, 9, owned=False)
    assert taken == [("fence", (9,)), (2, "no_key"), (7, "no_key"), (9, "update")]


def test_removing_several_links_takes_every_space_and_the_new_home_by_id(monkeypatch, taken):
    from types import SimpleNamespace as NS

    _state(monkeypatch, holder=5, in_use=[3, 5, 6])
    locks.lock_for_unlinks([NS(organization_id=8, makerspace_id=5), NS(organization_id=8, makerspace_id=6)])
    assert taken == [("fence", (5, 6)), (3, "no_key"), (5, "update"), (6, "update")]


def _pair(slug):
    from tests.l3_local.helpers import card_space

    low, high = card_space(f"{slug}-low"), card_space(f"{slug}-high")
    assert low.pk < high.pk
    organization = Organization.objects.create(name="Guild", slug=f"{slug}-guild")
    for space in (low, high):
        OrganizationMakerspace.objects.create(organization=organization, makerspace=space, relationship="owner")
    return low, high, organization


def _card(space, organization):
    from apps.card_designs.default_templates import default_document

    return CardDesign.objects.create(makerspace=space, domain="member_cards", organization=organization,
                                     document=default_document("member_cards"))


def _root(slug):
    from apps.accounts.models import User

    return User.objects.create_superuser(f"{slug}-root", email=f"{slug}@example.test", password="pw-long-1")


def _archive(root, space, _organization):
    from apps.makerspaces.lifecycle_archive import archive
    archive(space, root)


def _pause(root, space, _organization):
    from apps.space_controls.services_access import suspend
    suspend(root, space.pk, "safety checks first")


def _unlink(root, space, organization):
    from apps.organizations.services_console import change_link
    change_link(root, organization.pk, space.pk)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("leave", [_archive, _pause, _unlink])
def test_the_card_moves_from_a_higher_to_a_lower_space(leave):
    slug = f"odl{leave.__name__.replace('_', '-')}"
    low, high, organization = _pair(slug)
    design = _card(high, organization)
    leave(_root(slug), high, organization)
    design.refresh_from_db()
    assert design.makerspace_id == low.pk


@pytest.mark.django_db(transaction=True)
def test_a_space_that_comes_back_takes_the_card_from_a_closed_lower_holder():
    from apps.makerspaces.lifecycle_archive import unarchive

    low, high, organization = _pair("odl-back")
    design = _card(low, organization)
    Makerspace.objects.filter(pk__in=(low.pk, high.pk)).update(archived_at=timezone.now())
    unarchive(high, _root("odl-back"))
    design.refresh_from_db()
    assert design.makerspace_id == high.pk


@pytest.mark.django_db(transaction=True)
def test_a_purge_takes_the_lower_new_home_with_its_own_locks():
    from apps.makerspaces.lifecycle_purge import purge

    low, high, organization = _pair("odl-purge")
    design = _card(high, organization)
    Makerspace.objects.filter(pk=high.pk).update(archived_at=timezone.now())
    purge(Makerspace.objects.get(pk=high.pk), _root("odl-purge"))
    design.refresh_from_db()
    assert design.makerspace_id == low.pk and not Makerspace.objects.filter(pk=high.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_asking_for_the_card_again_moves_it_from_a_closed_lower_holder():
    from tests.fixed_roles.helpers import assign_builtin_roles
    from tests.l3_local.helpers import client, manager

    low, high, organization = _pair("odl-again")
    design = _card(low, organization)
    actor = manager(high)
    assign_builtin_roles(actor, low, "space_manager")
    Makerspace.objects.filter(pk=low.pk).update(archived_at=timezone.now())
    answer = client(actor).post(
        reverse("admin-organization-member-card-design", args=[organization.pk]), {}, format="json")
    assert answer.status_code == 200, answer.content
    design.refresh_from_db()
    assert design.makerspace_id == high.pk
