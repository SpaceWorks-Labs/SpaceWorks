"""Run the release upgrade forward through the real PostgreSQL migration graph."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.makerspaces.role_migration_mapping import FROZEN_BY_SLUG, LEGACY_HANDOUT_ACTIONS

pytestmark = pytest.mark.django_db(transaction=True)

PRE_FIXED_ROLES = [
    ("accounts", "0026_mfa_staff_invitations"),
    ("makerspaces", "0090_website_embedding"),
    ("machines", "0026_public_detail_materials_intake"),
]
FIXED_ROLES = [("makerspaces", "0092_fixed_roles_data")]
SPLIT = [("accounts", "0032_account_context")]
PRE_RESTORE = ("accounts", "0068_clerk_sign_in_provider")
RESTORE = ("accounts", "0069_restore_legacy_staff_authority")


@contextmanager
def legacy_database():
    # 0050 refuses a rewind and several migrations explicitly use public, so use
    # a scratch database with the same inspection pattern as historical_tables.
    original_name = connection.settings_dict["NAME"]
    name = f"ci_legacy_authority_{uuid4().hex}"
    identifier = connection.ops.quote_name(name)
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE DATABASE {identifier} TEMPLATE template0")
    connection.close()
    connection.settings_dict["NAME"] = name
    try:
        yield
    finally:
        connection.close()
        connection.settings_dict["NAME"] = original_name
        with connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE {identifier}")


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    # The state migrate() returns re-renders models lazily, so its reverse relations can still point at an
    # older class ("Cannot query MachineType: must be MachineType") once the ORM cascades or follows a
    # relation. Render the applied state afresh so every model in the registry agrees.
    return MigrationExecutor(connection)._create_project_state(with_applied_migrations=True).apps


def seed_legacy_grants(apps):
    User = apps.get_model("accounts", "User")
    Space = apps.get_model("makerspaces", "Makerspace")
    Membership = apps.get_model("makerspaces", "MakerspaceMembership")
    Role = apps.get_model("makerspaces", "MakerspaceRole")
    MachineType = apps.get_model("machines", "MachineType")
    RoleScope = apps.get_model("machines", "RoleMachineTypeScope")

    space = Space.objects.create(name="Release migration", slug="release-migration")
    roles = {}
    for slug in ("space_manager", "inventory_manager", "member"):
        _, name, legacy_role, grants = FROZEN_BY_SLUG[slug]
        roles[slug] = Role.objects.create(makerspace=space, name=name, slug=slug, legacy_role=legacy_role,
                                          granted_actions=sorted(grants), is_default=True, is_protected=True)
    roles["machines-and-events"] = Role.objects.create(
        makerspace=space, name="Machines and events", slug="machines-and-events",
        granted_actions=["manage_machines", "manage_events"],
    )
    roles["guest_admin"] = Role.objects.create(
        makerspace=space, name="Legacy handover", slug="guest_admin", granted_actions=sorted(LEGACY_HANDOUT_ACTIONS),
    )
    machine_types = [MachineType.objects.create(makerspace=space, name=slug, slug=slug).pk
                     for slug in ("legacy-lathe", "legacy-mill", "legacy-removed-type")]
    for type_id in machine_types:
        RoleScope.objects.create(role=roles["machines-and-events"], machine_type_id=type_id)

    def member(username, slug, *, status="active"):
        role = roles[slug]
        mirror = role.legacy_role or "custom"
        person = User.objects.create(username=username)
        membership = Membership.objects.create(user=person, makerspace=space, assigned_role=role,
                                               role=mirror, status=status, receives_notifications=False)
        return person.pk, membership.pk

    manager = member("release-space-manager", "space_manager")
    machine_manager = member("release-machine-manager", "machines-and-events")
    handover = member("release-handover", "guest_admin")
    plain = member("release-member", "member")
    revoked = member("release-revoked", "inventory_manager", status="revoked")
    root = User.objects.create(username="release-root", role="superadmin", is_superuser=True, is_staff=True)
    Membership.objects.create(user=root, makerspace=space, assigned_role=roles["space_manager"], role="space_manager")
    return space.pk, manager, machine_manager, handover, plain, revoked, root.pk, machine_types


def community_rows(apps, space_id):
    Membership = apps.get_model("makerspaces", "MakerspaceMembership")
    return set(Membership._base_manager.filter(makerspace_id=space_id, track="community").values_list(
        "pk", "user_id", "assigned_role__slug", "role", "status", "receives_notifications",
    ))


def assert_stash_absent():
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('accounts_legacy_authority_stash')")
        assert cursor.fetchone() == (None,)


@pytest.mark.allow_lock_inversion(reason="data migrations share one process; an upgrade runs with the app stopped")
def test_upgrade_retains_reviewed_staff_grants_on_the_same_accounts(capsys):
    with legacy_database():
        legacy = migrate(PRE_FIXED_ROLES)
        space_id, manager, machine_manager, handover, plain, revoked, root_id, type_ids = seed_legacy_grants(legacy)
        fixed = migrate(FIXED_ROLES)
        Role = fixed.get_model("makerspaces", "MakerspaceRole")
        inventory_id = Role.objects.get(makerspace_id=space_id, slug="inventory_manager").pk
        # Simulate a previously stored incompatible extra on a Space Manager.
        # Today's database guard requires Space Manager to stand alone.
        fixed.get_model("makerspaces", "MembershipAdditionalRole").objects.create(
            membership_id=manager[1], role_id=inventory_id,
        )
        split = migrate(SPLIT)
        split.get_model("machines", "MachineType").objects.filter(pk=type_ids[2]).delete()
        final = migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
        Membership = final.get_model("makerspaces", "MakerspaceMembership")
        User = final.get_model("accounts", "User")
        assert set(User.objects.values_list("pk", "account_kind", "role", "is_superuser", "is_staff")) == {
            (root_id, "platform", "superadmin", True, True),
            *((user_id, "member", "requester", False, False)
              for user_id, _ in (manager, machine_manager, handover, plain, revoked)),
        }
        assert community_rows(final, space_id) == {
            (membership_id, user_id, "member", "custom", status, False)
            for (user_id, membership_id), status in ((manager, "active"), (machine_manager, "active"),
                (handover, "active"), (plain, "active"), (revoked, "revoked"))
        }
        actual_grants = {}
        for row in Membership._base_manager.filter(makerspace_id=space_id, track="staff"):
            actual_grants[row.user_id] = (
                row.assigned_role.slug, row.role, row.status, row.receives_notifications,
                set(row.additional_roles.values_list("role__slug", flat=True)),
                set(row.machine_type_scopes.values_list("machine_type_id", flat=True)),
            )
        assert actual_grants == {
            manager[0]: ("space_manager", "space_manager", "active", False, set(), set()),
            machine_manager[0]: ("machine_manager", "machine_manager", "active", False, {"event_manager"}, set(type_ids[:2])),
            handover[0]: ("handover", "handover", "active", False, set(), set()),
            revoked[0]: ("inventory_manager", "inventory_manager", "revoked", False, set(), set()),
        }
        assert_stash_absent()
        warnings = [line for line in capsys.readouterr().out.splitlines() if line.startswith("WARNING legacy staff")]
        assert warnings == [
            f"WARNING legacy staff grant skipped: makerspace_id={space_id} user_id={manager[0]} "
            f"membership_id={manager[1]} additional_role_id={inventory_id} reason=role_cannot_combine",
            f"WARNING legacy staff grant skipped: makerspace_id={space_id} user_id={machine_manager[0]} "
            f"membership_id={machine_manager[1]} machine_type_id={type_ids[2]} reason=machine_type_missing_or_out_of_scope",
            "WARNING legacy staff grants skipped: count=2",
        ]

        # An already classified database without a stash may contain live grants.
        # Reapplying the restore step to that shape must leave every row alone.
        prior = migrate([PRE_RESTORE])
        memberships = prior.get_model("makerspaces", "MakerspaceMembership")._base_manager
        before = list(memberships.order_by("pk").values())
        assert_stash_absent()
        final = migrate([RESTORE])
        assert list(final.get_model("makerspaces", "MakerspaceMembership")._base_manager.order_by("pk").values()) == before
        assert capsys.readouterr().out == ""
        assert_stash_absent()
