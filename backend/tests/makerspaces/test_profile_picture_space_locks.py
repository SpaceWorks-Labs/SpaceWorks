"""A changed picture is written in every space of the person, so each of them is locked before the profile row."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.utils import timezone as django_timezone

from apps.audit.models import AuditLog
from apps.inventory import public_image_storage
from apps.makerspaces import profile_images
from apps.makerspaces.account_profile import account_profile_for, mirror_avatar
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MemberProfile
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.makerspaces.test_member_profiles_p12 import make_space, member

CLOSED = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _space(pk, state="active", archived_at=None):
    return Makerspace(pk=pk, lifecycle_state=state, archived_at=archived_at)


@pytest.mark.parametrize("space, refusal, role", [
    (_space(1), None, "write"),
    (_space(1, archived_at=CLOSED), None, "write"),
    (_space(1, state="aborted"), None, "lock_only"),
    (_space(1), SpaceSuspended(), "lock_only"),
    (_space(1), SpaceReadOnly(), "lock_only"),
    (_space(1), SourceMigrationGateClosed("moved", source_state="migrated_out"), "lock_only"),
])
def test_only_a_space_that_is_being_copied_refuses(monkeypatch, space, refusal, role):
    def gate(_ids):
        if refusal is not None:
            raise refusal

    monkeypatch.setattr(profile_images, "assert_gates", gate)
    assert profile_images._role_in(space) == role
    refusal = SourceMigrationGateClosed("moving", source_state="quiesced")
    with pytest.raises(SourceMigrationGateClosed):
        profile_images._role_in(space)


def test_all_spaces_are_locked_in_one_call(monkeypatch):
    locked = []
    monkeypatch.setattr(profile_images, "lock_makerspace_rows", lambda ids, **options: locked.append((set(ids), options)) or [])
    monkeypatch.setattr(profile_images, "_role_in", lambda space: "lock_only" if space.pk == 3 else "write")
    monkeypatch.setattr(MemberProfile, "objects", SimpleNamespace(filter=lambda **_kw: SimpleNamespace(values=lambda _name: ())))
    monkeypatch.setattr(Makerspace, "objects", SimpleNamespace(filter=lambda **_kw: SimpleNamespace(
        order_by=lambda _name: [_space(1), _space(2, archived_at=CLOSED), _space(3)])))
    profile_images._lock_spaces(_space(4), _space(3), pictured_user=object())
    (ids, options), = locked
    assert ids == {1, 2, 3, 4} and options["role"] == {1: "write", 2: "write", 3: "write", 4: "write"}
    assert options["archived_cleanup"] == {2} and options["no_key"]
    profile_images._lock_spaces(None, None)
    assert len(locked) == 1  # a project picture of somebody without a space writes in no space


@pytest.fixture
def person(monkeypatch):
    """Somebody with a picture in two spaces."""
    monkeypatch.setattr(public_image_storage, "object_size", lambda _key: 5)
    home, other = make_space("picture-home"), make_space("picture-other")
    user = member(home).user
    MakerspaceMembership.objects.create(user=user, makerspace=other, role=MakerspaceMembership.Role.CUSTOM,
                                        assigned_role=other.roles.get(slug="member"), status="active")
    profile = account_profile_for(user)
    key = f"account/{user.pk}/face.png"
    type(profile).objects.filter(pk=profile.pk).update(avatar_key=key)
    mirror_avatar(user, key)
    rows = MemberProfile.objects.filter(membership__user=user)
    assert set(rows.values_list("membership__makerspace_id", "avatar_key")) == {(home.pk, key), (other.pk, key)}
    return SimpleNamespace(profile=profile, home=home, other=other, rows=rows)


def _close_gate(space, state):
    now = django_timezone.now()
    SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": state, "owner_id": uuid4(), "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})


def _remove(person):
    profile_images.set_avatar(person.profile, "", makerspace=person.home)
    assert set(person.rows.values_list("avatar_key", flat=True)) == {""}
    assert AuditLog.objects.filter(makerspace=person.home, action="member.profile_image_cleared").count() == 1


@pytest.mark.django_db
def test_a_removed_picture_goes_in_every_space(person):
    _remove(person)  # the suite's write admission check fails here when a space is not locked


@pytest.mark.django_db
def test_a_removed_picture_goes_in_an_archived_space_too(person):
    Makerspace.objects.filter(pk=person.other.pk).update(archived_at=django_timezone.now())
    _remove(person)


@pytest.mark.django_db
@pytest.mark.allow_unadmitted_write(reason="A person removes their own picture; a paused, read-only or moved space cannot refuse.")
@pytest.mark.parametrize("state", ["paused", "read_only", "moved"])
def test_a_closed_space_of_the_person_never_refuses(person, state):
    if state == "paused":
        Makerspace.objects.filter(pk=person.other.pk).update(lifecycle_state="suspended")
    elif state == "read_only":
        SpaceControlState.objects.update_or_create(
            makerspace=person.other, defaults={"read_only_at": django_timezone.now(), "read_only_source": "manual"})
    else:
        _close_gate(person.other, "migrated_out")
    _remove(person)


@pytest.mark.django_db
def test_a_space_that_is_being_copied_refuses_and_nothing_changes(person):
    _close_gate(person.other, "quiesced")
    with pytest.raises(SourceMigrationGateClosed):
        profile_images.set_avatar(person.profile, "", makerspace=person.home)
    assert "" not in person.rows.values_list("avatar_key", flat=True)
