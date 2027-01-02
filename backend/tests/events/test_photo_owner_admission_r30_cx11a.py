"""R17/520/566: owner photo selection repeats live standing before custody."""
from contextlib import contextmanager
from uuid import uuid4

import pytest
from django.test import override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.credentials.models import EventCredentialCommand, EventRegistrationCredential
from apps.events.profile_photos import selection_workflow as selection
from apps.events.profile_photos.models import EventMemberCard, EventMemberPresentation, EventPresentationCommand
from apps.makerspaces.models_profiles import MemberProfile
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(space):
    models = (EventRegistrationCredential, EventCredentialCommand, EventMemberPresentation,
              EventPresentationCommand, EventMemberCard, AuditLog)
    return retained(space), tuple(list(model.objects.order_by("pk").values()) for model in models)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("change", ["participation", "disabled"])
def test_photo_selection_repeats_owner_standing_before_any_key_preparation_and_restores(
        cold_event_world, native, change, monkeypatch):
    space, event, _, registration, _, _, _ = cold_event_world
    owner = registration.member
    client = member_client(owner, native)
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        profile, _ = MemberProfile.objects.get_or_create(
            membership=owner.makerspace_memberships.get(makerspace=space))
        row = EventMemberPresentation.objects.create(event=event, member=owner, version=1)
        EventPresentationCommand.objects.create(presentation=row, operation_id=uuid4(),
            request_sha256="a" * 64, result=selection.project_owner(row))
        EventRegistrationCredential.objects.create(registration=registration, generation=1,
            token_digest="b" * 64, token_ciphertext=b"retained credential", key_version=1,
            expires_at=event.ends_at)
    body = {"operation_id": str(uuid4()), "expected_version": 1, "profile_id": profile.pk,
            "membership_id": profile.membership_id, "source_revision": selection.source_revision(profile),
            "print_photo_consent": False, "public_card_consent": False, "public_card_scopes": []}
    url = reverse("events-programme-member-presentation-detail",
                  kwargs={"makerspace_id": space.pk, "pk": event.pk})
    original, snapshots, calls, observations = selection.event_command, [], [], []

    @contextmanager
    def changed(*args, **kwargs):
        if change == "participation":
            from apps.core.lock_order import makerspace_write_boundary

            with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
                type(registration).objects.filter(pk=registration.pk).update(status="cancelled")
        else:
            User.objects.filter(pk=owner.pk).update(is_active=False)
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
    no_custody(space)
    if change == "participation":
        type(registration).objects.filter(pk=registration.pk).update(status="registered")
    else:
        User.objects.filter(pk=owner.pk).update(is_active=True)
    before_audit = AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count()
    selected = client.patch(url, body, format="json")
    assert response_pair(selected) == (200, None), selected.data
    row.refresh_from_db()
    assert (row.version, row.selected_profile_id, row.selected_membership_id) == (2, profile.pk, profile.membership_id)
    assert selected.data == selection.project_owner(row)
    assert EventPresentationCommand.objects.filter(presentation=row).count() == 2
    assert EventPresentationCommand.objects.get(presentation=row, operation_id=body["operation_id"]).result == selected.data
    assert AuditLog.objects.filter(makerspace=space, action="event.presentation_updated").count() == before_audit + 1
    assert list(AuditLog.objects.filter(makerspace=space, action="event.presentation_updated",
        target_id=str(row.pk)).values_list("actor_id", "meta")) == [(owner.pk, {
            "version": 2, "consent_revision": 1, "print_photo_consent": False,
            "public_card_consent": False, "scopes": []})]
    saved = snapshot(space)
    replay = client.patch(url, body, format="json")
    assert response_pair(replay) == (200, None) and replay.data == selected.data
    assert snapshot(space) == saved
    no_custody(space)
