"""backend-B15-r4 F1: importing the same list again names the held number and imports the rest."""
import pytest

from apps.admin_api import bulk_import_members as members
from apps.admin_api.bulk_import_members_apply import apply_members
from apps.makerspaces.models import ImportedMember
from tests.admin_api.test_member_scope_b15 import World

MAPPING = {"email": "email", "name": "name", "member_number": "number"}


def _row(email, number, name="Asha"):
    return {"email": email, "number": number, "name": name}


def _plan(rows, **existing):
    base = {"member_emails": set(), "pending": {}, "numbers": {}, "plans": {}}
    return members.plan_rows(None, rows, MAPPING, existing={**base, **existing})


def test_a_number_held_by_a_living_member_is_skipped_and_named_without_a_database():
    numbers = {"A-1": "old@example.test"}
    mine, other = _plan([_row("old@example.test", "A-1"), _row("new@example.test", "A-2")],
                        numbers=numbers, held={"A-1": "already_member"})
    assert (mine["action"], mine["reason"], other["action"]) == ("skip", "already_member", "create")
    taken, = _plan([_row("ravi@example.test", "A-1", "Ravi")], numbers=numbers, holders={"A-1": "Asha"})
    assert (taken["reason"], taken["number_owner"]) == ("duplicate_member_number", "Asha")
    left, = _plan([_row("old@example.test", "A-1")], numbers=numbers, held={})
    assert left["action"] == "create"


def _import(world, rows):
    batch, results = apply_members(world.boss, world.space, rows, MAPPING)
    return [(item["action"], item["reason"]) for item in results]


def _accepted(world, email):
    _import(world, [_row(email, "A-1")])
    record = ImportedMember.objects.get(makerspace=world.space, external_number="A-1")
    membership = world.member("asha-account", world.inside)
    record.status, record.membership = ImportedMember.Status.ACCEPTED, membership
    record.save(update_fields=["status", "membership"])
    record.invitation.state = "active"  # the invitation was used when they joined
    record.invitation.save(update_fields=["state"])
    return record, membership


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("left", [True, False])
def test_reimport_after_the_member_left_or_changed_address(left):
    world = World(f"r4-again-{int(left)}")
    record, membership = _accepted(world, "asha@example.test")
    membership.user.email = "asha-now@example.test"
    membership.user.save(update_fields=["email"])
    if left:
        membership.status = "revoked"
        membership.save(update_fields=["status"])
    outcome = _import(world, [_row("asha@example.test", "A-1"), _row("second@example.test", "A-2", "Sam")])
    assert outcome == [("create", "") if left else ("skip", "already_member"), ("create", "")]
    record.refresh_from_db()
    assert (record.status, record.external_number) == ("accepted", "" if left else "A-1")


@pytest.mark.django_db(transaction=True)
def test_a_dead_invitation_gives_its_number_to_a_pending_row():
    world = World("r4-dead")
    _import(world, [_row("ravi@example.test", "A-1", "Ravi"), _row("asha@example.test", "")])
    ravi = ImportedMember.objects.get(makerspace=world.space, email="ravi@example.test")
    ravi.invitation.state = "canceled"
    ravi.invitation.save(update_fields=["state"])
    outcome = _import(world, [_row("asha@example.test", "A-1"), _row("second@example.test", "A-2", "Sam")])
    assert outcome == [("update", ""), ("create", "")]
    living = ImportedMember.objects.filter(makerspace=world.space, external_number="A-1").exclude(
        status=ImportedMember.Status.CANCELLED)
    assert living.get().email == "asha@example.test"
    ravi.refresh_from_db()
    assert ravi.status == ImportedMember.Status.CANCELLED
