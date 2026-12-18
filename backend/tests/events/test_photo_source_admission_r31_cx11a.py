"""517/520: requested source eligibility precedes custody, writes and replay."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.encryption.cache import dek_cache
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.preparation import prepare_tenants
from apps.events.credentials.models import EventRegistrationCredential
from apps.events.profile_photos import selection_workflow as selection
from apps.events.profile_photos.models import EventMemberPresentation, EventPresentationCommand
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_profiles import MemberProfile
from tests.events.checkin_helpers import add_membership
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation
from tests.events.test_photo_owner_admission_r30_cx11a import snapshot as event_snapshot
from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_helpers import live_space
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(space):
    return (event_snapshot(space), list(MakerspaceEncryptionKey.objects.order_by("pk").values()),
            list(MakerspaceMembership.objects.order_by("pk").values()),
            list(MemberProfile.objects.order_by("pk").values()))


def source_profile(space, owner, cross_tenant):
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        source = live_space("photo-source-r31", {"membership", "member_accounts"}) if cross_tenant else space
        membership = add_membership(source, owner) if cross_tenant else owner.makerspace_memberships.get(makerspace=space)
        profile, _ = MemberProfile.objects.get_or_create(membership=membership)
    # Match the event fixture's encrypted/no-key state, then evict all custody.
    if cross_tenant and MakerspaceEncryptionKey.objects.filter(makerspace=space).exists():
        with prepare_tenants((source.pk,)):
            pass
    dek_cache.clear()
    return source, membership, profile


def selection_body(profile, version=0):
    return {"operation_id": str(uuid4()), "expected_version": version,
            "profile_id": profile.pk if profile else None,
            "membership_id": profile.membership_id if profile else None,
            "source_revision": selection.source_revision(profile) if profile else None,
            "print_photo_consent": False, "public_card_consent": False, "public_card_scopes": []}


def change_source(source, membership, change, *, restore=False):
    from apps.core.lock_order import makerspace_write_boundary

    with makerspace_write_boundary((source.pk,), role="write", pii_tenants=()):
        if change == "module":
            modules = set(source.enabled_modules)
            modules.add("membership") if restore else modules.discard("membership")
            type(source).objects.filter(pk=source.pk).update(enabled_modules=sorted(modules))
        else:
            MakerspaceMembership.objects.filter(pk=membership.pk).update(status="active" if restore else "revoked")


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("change", ["module", "revoked"])
@pytest.mark.parametrize("cross_tenant", [False, True], ids=["host-source", "other-source"])
@pytest.mark.parametrize("command", ["new", "existing", "replay"])
def test_requested_source_off_or_revoked_refuses_before_preparation_writes_and_receipt_replay(
        cold_event_world, native, change, cross_tenant, command, monkeypatch):
    space, event, _, registration, _, _, _ = cold_event_world
    owner = registration.member
    client = member_client(owner, native)
    source, membership, profile = source_profile(space, owner, cross_tenant)
    original_keys = list(MakerspaceEncryptionKey.objects.order_by("pk").values())
    url = reverse("events-programme-member-presentation-detail", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    body = selection_body(profile)
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        # Seed through the real command, retaining a real receipt/audit without
        # provisioning optional PII keys in the no-key fixture.
        if command == "replay":
            seeded = client.patch(url, body, format="json")
            assert response_pair(seeded) == (200, None), seeded.data
        elif command == "existing":
            EventMemberPresentation.objects.create(event=event, member=owner)
        EventRegistrationCredential.objects.create(registration=registration, generation=1,
            token_digest="c" * 64, token_ciphertext=b"retained source credential", key_version=1,
            expires_at=event.ends_at)
    keys = list(MakerspaceEncryptionKey.objects.order_by("pk").values())
    assert keys == original_keys
    audits = AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count()
    assert audits == int(command == "replay")
    original, snapshots, calls, observations = selection.event_command, [], [], []

    @contextmanager
    def changed(*args, **kwargs):
        # Initial API standing and source identity checks have already passed.
        change_source(source, membership, change)
        snapshots.append(snapshot(space))
        with monkeypatch.context() as blocked:
            calls.append(block_all_preparation(blocked))
            with no_writes():
                try:
                    with original(*args, **kwargs):
                        yield
                finally:
                    observations.append(snapshot(space) == snapshots[-1])

    with monkeypatch.context() as timing:
        timing.setattr(selection, "event_command", changed)
        refused = client.patch(url, body, format="json")
    assert response_pair(refused) == (404, "not_found"), refused.data
    assert calls == [[]] and observations == [True] and len(snapshots) == 1
    assert snapshot(space) == snapshots[0]
    assert list(MakerspaceEncryptionKey.objects.order_by("pk").values()) == keys
    assert EventMemberPresentation.objects.filter(event=event, member=owner).count() == int(command != "new")
    assert EventPresentationCommand.objects.filter(presentation__event=event).count() == int(command == "replay")
    assert AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count() == audits
    no_custody(space)
    no_custody(source)
    change_source(source, membership, change, restore=True)
    restored = client.patch(url, body, format="json")
    assert response_pair(restored) == (200, None), restored.data
    row = EventMemberPresentation.objects.get(event=event, member=owner)
    assert (row.version, row.consent_revision, row.selected_profile_id, row.selected_membership_id) == (
        1, 1, profile.pk, membership.pk)
    assert restored.data == selection.project_owner(row)
    assert EventPresentationCommand.objects.filter(presentation=row).count() == 1
    assert EventPresentationCommand.objects.get(presentation=row, operation_id=body["operation_id"]).result == restored.data
    assert list(AuditLog.objects.filter(makerspace=space, action="event.presentation_updated",
        target_id=str(row.pk)).values_list("actor_id", "meta")) == [(owner.pk, {
            "version": 1, "consent_revision": 1, "print_photo_consent": False,
            "public_card_consent": False, "scopes": []})]
    if command == "replay":
        assert restored.data == seeded.data
    saved = snapshot(space)
    replay = client.patch(url, body, format="json")
    assert response_pair(replay) == (200, None) and replay.data == restored.data
    assert snapshot(space) == saved
    no_custody(space)
    no_custody(source)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("change", ["module", "revoked"])
@pytest.mark.parametrize("replace", [False, True], ids=["clear", "replace"])
def test_ineligible_previous_source_can_be_cleared_or_replaced_with_both_tenant_fences(
        cold_event_world, native, change, replace, monkeypatch):
    space, event, _, registration, _, _, _ = cold_event_world
    owner = registration.member
    client = member_client(owner, native)
    source, membership, old_profile = source_profile(space, owner, True)
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        new_profile, _ = MemberProfile.objects.get_or_create(
            membership=owner.makerspace_memberships.get(makerspace=space))
        row = EventMemberPresentation.objects.create(event=event, member=owner, version=1,
            consent_revision=1, selected_profile=old_profile, selected_membership=membership,
            source_revision=selection.source_revision(old_profile))
    change_source(source, membership, change)
    body = selection_body(new_profile if replace else None, version=1)
    url = reverse("events-programme-member-presentation-detail", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    original, scopes, held_scopes = selection.event_command, [], []

    @contextmanager
    def declared(*args, **kwargs):
        scopes.append(set(kwargs["tenant_ids"]))
        with original(*args, **kwargs) as admitted:  # the command yields (event, locks) and the caller unpacks it
            from apps.events.programme_locks import current_locks
            held = current_locks(event.pk)
            held_scopes.append((set(held.tenant_ids), set(held.account_ids)))
            yield admitted

    before = AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count()
    with monkeypatch.context() as timing:
        timing.setattr(selection, "event_command", declared)
        changed = client.patch(url, body, format="json")
    assert response_pair(changed) == (200, None), changed.data
    assert scopes == [{space.pk, source.pk} if replace else {source.pk}]
    assert len(held_scopes) == 1 and held_scopes[0][0] == {space.pk, source.pk}
    assert owner.pk in held_scopes[0][1]
    row.refresh_from_db()
    assert (row.version, row.consent_revision, row.selected_profile_id, row.selected_membership_id) == (
        2, 2, new_profile.pk if replace else None, new_profile.membership_id if replace else None)
    assert AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count() == before + 1
    assert EventPresentationCommand.objects.filter(presentation=row).count() == 1
    assert changed.data == selection.project_owner(row)
    saved = snapshot(space)
    replay = client.patch(url, body, format="json")
    assert response_pair(replay) == (200, None) and replay.data == changed.data
    assert snapshot(space) == saved
