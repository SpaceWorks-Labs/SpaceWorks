from tests.account_split.sweep_helpers import (
    create_test_user as _create_test_user,
)
import pytest

from apps.accounts.models import User
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.tenant_migration.tenant_dump_user_closure import build_user_closure
from apps.tenant_migration.tenant_dump_user_rows import (
    apply_user_closure,
    excluded_stub_profile_object_keys,
)


pytestmark = pytest.mark.django_db


def test_stub_profile_projects_and_exclusive_objects_are_dropped():
    space = Makerspace.objects.create(name="Profile source", slug="profile-source")
    foreign = Makerspace.objects.create(name="Profile foreign", slug="profile-foreign")
    full = _create_test_user(username="profile-full")
    stub = _create_test_user(username="profile-stub")
    full_membership = MakerspaceMembership.objects.create(
        makerspace=space,
        user=full,
        assigned_role=space.roles.get(slug="member"),
        role="custom",
    )
    stub_membership = MakerspaceMembership.objects.create(
        makerspace=space,
        user=stub,
        assigned_role=space.roles.get(slug="member"),
        role="custom",
    )
    MakerspaceMembership.objects.create(
        makerspace=foreign,
        user=stub,
        assigned_role=foreign.roles.get(slug="member"),
        role="custom",
    )
    rows = {
        "events.EventRegistration": (
            {"id": 1, "member_id": full.pk},
            {"id": 2, "member_id": stub.pk},
        ),
        "makerspaces.MakerspaceMembership": (
            {"id": full_membership.pk, "user_id": full.pk},
            {"id": stub_membership.pk, "user_id": stub.pk},
        ),
        "makerspaces.MemberProfile": (
            {"id": 10, "membership_id": full_membership.pk, "avatar_key": "full/avatar.png"},
            {"id": 11, "membership_id": stub_membership.pk, "avatar_key": "stub/avatar.png"},
        ),
        "makerspaces.MemberProject": (
            {"id": 20, "profile_id": 10, "image_key": "full/project.png"},
            {"id": 21, "profile_id": 11, "image_key": "stub/project.png"},
        ),
    }
    rows["accounts.User"] = tuple(
        User.objects.filter(pk__in=(full.pk, stub.pk)).values(
            *(field.attname for field in User._meta.concrete_fields)
        )
    )
    closure = build_user_closure(rows, space.pk, "capture-profiles")

    projected = apply_user_closure(rows, closure)
    excluded = excluded_stub_profile_object_keys(rows, projected)

    assert [row["id"] for row in projected["makerspaces.MemberProfile"]] == [10]
    assert [row["id"] for row in projected["makerspaces.MemberProject"]] == [20]
    assert excluded == {"stub/avatar.png", "stub/project.png"}


def test_a_stub_persons_card_travels_without_the_photo():
    from types import SimpleNamespace

    def card(pk, **holder):
        return {"id": pk, **holder, "photo_object_key": f"faces/{pk}.png", "photo_content_type": "image/png",
                "photo_size_bytes": 9, "photo_consent_at": "2027-01-01", "photo_consent_version": "v1"}

    rows = {
        "makerspaces.MakerspaceMembership": ({"id": 5, "user_id": 1}, {"id": 6, "user_id": 2}),
        "makerspaces.MemberCard": (card(1, membership_id=5), card(2, membership_id=6), card(3, membership_id=None)),
        "id_programmes.IdProgrammeCard": (card(4, user_id=1), card(5, user_id=2)),
        "events.EventIdCard": (card(6, person_id=1), card(7, person_id=2)),
    }
    projected = apply_user_closure(rows, SimpleNamespace(stubbed_user_ids={2}))

    photos = {row["id"]: row["photo_object_key"] for label in rows if "Card" in label for row in projected[label]}
    assert photos == {1: "faces/1.png", 2: "", 3: "faces/3.png", 4: "faces/4.png", 5: "", 6: "faces/6.png", 7: ""}
    emptied = projected["makerspaces.MemberCard"][1]  # the photo columns are all set or all empty (a table check)
    assert (emptied["photo_content_type"], emptied["photo_size_bytes"], emptied["photo_consent_at"],
            emptied["photo_consent_version"]) == ("", None, None, "")
    assert excluded_stub_profile_object_keys(rows, projected) == {"faces/2.png", "faces/5.png", "faces/7.png"}
