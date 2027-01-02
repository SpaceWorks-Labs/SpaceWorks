import re
from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext

from apps.events.profile_photos.models import EventMemberPresentation
from apps.events.profile_photos.selection_workflow import select, source_revision
from apps.makerspaces.models_profiles import MemberProfile
from tests.events.programme.profile_photos.test_selection import setup
from tests.lock_order_tracker import track_lock_order

pytestmark = pytest.mark.django_db(transaction=True)


def selected():
    event, member, profile = setup()
    result = select(event.pk, actor=member, operation_id=uuid4(), expected_version=0,
        profile_id=profile.pk, membership_id=profile.membership_id, source_revision=source_revision(profile),
        print_photo_consent=True, public_card_consent=True, public_card_scopes=["team"])
    return profile, EventMemberPresentation.objects.get(pk=result["id"])


def assert_cleared(row):
    row.refresh_from_db()
    assert row.selected_profile_id is None and row.selected_membership_id is None
    assert not row.print_photo_consent and not row.public_card_consent and row.public_card_scopes == []
    assert not row.source_revision and row.consented_at is None and row.revoked_at is not None


@pytest.mark.parametrize("source", ["profile", "membership"])
def test_orm_source_deletion_clears_both_references_and_consents_together(source):
    profile, row = selected()
    old_version, old_consent = row.version, row.consent_revision
    (profile if source == "profile" else profile.membership).delete()
    assert_cleared(row)
    assert row.version == old_version + 1 and row.consent_revision == old_consent + 1


def test_rollback_of_source_deletion_restores_selection_and_consent():
    profile, row = selected()
    profile_id = profile.pk
    with pytest.raises(RuntimeError):
        with transaction.atomic():
            profile.delete()
            assert_cleared(row)
            raise RuntimeError("Rollback parent deletion")
    row.refresh_from_db()
    assert MemberProfile.objects.filter(pk=profile_id).exists()
    assert row.selected_profile_id == profile_id and row.print_photo_consent and row.public_card_consent


def test_sql_profile_delete_cannot_leave_a_half_selection():
    profile, row = selected()
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("DELETE FROM makerspaces_memberprofile WHERE id=%s", [profile.pk])
    assert_cleared(row)


def test_ordered_source_deletion_discovers_foreign_event_before_locks():
    from apps.events.profile_photos.deletion import delete_source
    profile, row = selected()
    delete_source("profile", profile.pk, actor=row.member)
    assert_cleared(row)


def test_tenant_purge_locks_source_and_host_before_the_foreign_event():
    from apps.makerspaces.lifecycle_purge import tenant_purge_scope

    profile, row = selected()
    source = profile.membership.makerspace_id
    host = row.event.makerspace_id
    assert source != host
    with CaptureQueriesContext(connection) as captured, tenant_purge_scope(source) as (locked, clear_presentations):
        assert locked.pk == source
        clear_presentations(None)

    sql = [query["sql"] for query in captured]
    spaces = next(i for i, stmt in enumerate(sql) if 'FROM "makerspaces_makerspace"' in stmt and "FOR UPDATE" in stmt)
    event = next(i for i, stmt in enumerate(sql) if 'FROM "events_event"' in stmt and "FOR UPDATE" in stmt)
    assert spaces < event
    # Both spaces in one statement; ORDER BY below is what fixes the lock order, not the order of the list.
    locked_ids = re.search(r'"id" IN \((\d+), (\d+)\)', sql[spaces])
    assert locked_ids and {int(pk) for pk in locked_ids.groups()} == {source, host}
    assert 'ORDER BY "makerspaces_makerspace"."id" ASC' in sql[spaces]
    assert_cleared(row)


def test_admin_confirmed_purge_discovers_cross_space_event_before_delete_transaction(client):
    from django.urls import reverse
    from django.utils import timezone
    from apps.makerspaces.models import Makerspace
    from tests.accounts.reauth_helpers import force_recent_control_login
    from tests.governance.test_gov_lifecycle import platform

    profile, row = selected()
    source_id, host_id = profile.membership.makerspace_id, row.event.makerspace_id
    assert source_id != host_id
    Makerspace.objects.filter(pk=source_id).update(archived_at=timezone.now())
    force_recent_control_login(client, platform())
    url = reverse("admin:makerspaces_makerspace_delete", args=[source_id])
    assert client.get(url).status_code == 200
    assert Makerspace.objects.filter(pk=source_id).exists()
    with track_lock_order(pii=True) as traces:
        response = client.post(url, {"post": "yes"})
    assert (response.status_code, response.url) == (302, reverse("admin:makerspaces_makerspace_changelist"))
    expected = [(0, "pii_global"), *((0, f"pii_tenant:{pk}") for pk in sorted((source_id, host_id)))]
    purge_trace = next(trace for trace in traces if (3, "events_event") in trace)
    assert purge_trace[:3] == expected
    assert not Makerspace.objects.filter(pk=source_id).exists()
    assert_cleared(row)


def test_the_copy_a_move_left_can_be_purged_when_a_photo_was_chosen_from_it():
    """Decision 2350: the operator's way out of a blocked account deletion. Its gate never opens again."""
    from django.utils import timezone
    from apps.makerspaces import lifecycle
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from tests.governance.test_gov_lifecycle import platform

    profile, row = selected()
    space, now = profile.membership.makerspace, timezone.now()
    Makerspace.objects.filter(pk=space.pk).update(archived_at=now)
    SourceMigrationGate.objects.create(makerspace=space, state="migrated_out", owner_id=uuid4(), heartbeat_at=now,
                                       lease_expires_at=now)
    lifecycle.purge(space, platform())
    assert not Makerspace.objects.filter(pk=space.pk).exists()
    assert_cleared(row)


def test_erased_account_cannot_reselect_a_photo():
    from apps.accounts.saved_details.lifecycle import erase_account_vault
    from apps.encryption.account_write_fence import AccountKeyChanged
    profile, row = selected()
    member = row.member
    erase_account_vault(member.pk, actor=member)
    assert_cleared(row)
    with pytest.raises(AccountKeyChanged):
        select(row.event_id, actor=member, operation_id=uuid4(), expected_version=row.version,
            profile_id=profile.pk, membership_id=profile.membership_id, source_revision=source_revision(profile),
            print_photo_consent=True)
