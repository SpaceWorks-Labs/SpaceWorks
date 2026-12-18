"""Switch changes at command entry refuse before independent key preparation."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.events import services_write_boundary
from tests.events.pairwise_helpers import command, pairwise_round, pairwise_world
from tests.events.route_helpers_cx11a_a3 import send, staff_world
from tests.events.test_certificate_preparation_boundary_r25_cx11a import encrypted, block_preparation, no_custody
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-cache"])
@pytest.mark.parametrize("kind", ["pairwise", "volunteer", "mentor"])
def test_live_command_admission_precedes_every_key_call_and_restores(settings, monkeypatch, native, cold, kind):
    if kind == "pairwise":
        world = pairwise_world(settings, monkeypatch, projects=2, judges=1)
        round_ = pairwise_round(world)
        judge = world.judges[0]
        client = client_for(judge, world.space, False)
        if native:
            # Decision 173: an event judge steps up to this event, without a staff role.
            from rest_framework.test import APIClient
            from apps.accounts.services_device_tokens import issue_device_token_pair
            from apps.makerspaces.models import MakerspaceMembership
            from tests.accounts.account_factories import device_grant
            grant = device_grant(judge, authority="event", event_id=world.event.pk, login_method="password")
            assert (grant.authority, grant.event_id, grant.staff_makerspace_id) == ("event", world.event.pk, None)
            assert not MakerspaceMembership.staff_tracks.filter(user=judge).exists()
            access, _, _ = issue_device_token_pair(judge, grant)
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        from apps.events.judging.models_pairwise import JudgePairwiseCursor
        version = JudgePairwiseCursor.objects.get(round=round_, judge_id=world.roles[0]).version
        data = command(version)
        url = reverse("events-programme-admin-pairwise-next", kwargs={"pk": world.event.pk, "round_id": round_.pk})
        def invoke():
            return client.post(url, data, format="json", HTTP_IDEMPOTENCY_KEY=str(data["operation_id"]))
        feature, expected = "events.pairwise_judging", (404, "not_found")
    else:
        settings.PII_ENCRYPTION_ENABLED = False
        space, client, _, rows = staff_world(native)
        world = SimpleNamespace(space=space)
        posting = rows["posting"]
        if kind == "mentor":
            from apps.events.contributions.models_roles import EventRolePosting
            posting = EventRolePosting.objects.create(event=rows["event"], makerspace=space,
                role="mentor", title="Office hours", opens_at=rows["event"].starts_at, closes_at=rows["event"].ends_at)
        data = command(posting.version, title="Restored posting")
        def invoke():
            return send(client, "admin-volunteer-postings-detail",
                {"pk": rows["event"].pk, "posting_id": posting.pk}, data, "patch")
        feature = "events.mentoring" if kind == "mentor" else "events.volunteering"
        expected = (404, "feature_disabled")
    original = services_write_boundary.write_boundary
    saved, frozen, calls = [], [], []
    with encrypted(world, cold), monkeypatch.context() as timing:
        @contextmanager
        def switched(target, **kwargs):
            saved.append(disable(world.space, feature))
            frozen.append(retained(world.space))
            with monkeypatch.context() as blocked:
                calls.append(block_preparation(blocked, world))
                with no_writes(http=True), original(target, **kwargs):
                    yield
        timing.setattr(services_write_boundary, "write_boundary", switched)
        assert response_pair(invoke()) == expected
        assert len(saved) == 1 and calls == [[]]
        assert retained(world.space) == frozen[0]
        no_custody(world)
        timing.setattr(services_write_boundary, "write_boundary", original)
        field, values = saved[0]
        setattr(world.space, field, values)
        world.space.save(update_fields=[field])
        response = invoke()
        assert response_pair(response) == (200, None), response.data
        if kind == "pairwise":
            cursor = JudgePairwiseCursor.objects.get(round=round_, judge_id=world.roles[0])
            assert cursor.version == version + 1
        else:
            posting.refresh_from_db()
            assert (posting.title, posting.version) == ("Restored posting", data["expected_version"] + 1)
        from apps.events.models import EventCommandReceipt
        assert EventCommandReceipt.objects.filter(operation_uuid=data["operation_id"]).count() == 1
        no_custody(world)
