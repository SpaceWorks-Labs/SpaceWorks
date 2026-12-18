"""Backend R1 finding 4: real anonymous published projections, with/without PII."""
import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.encryption.crypto import is_envelope
from apps.events.submissions.pii import prepare_documents
from tests.encryption.conftest import enabled_encryption
from tests.events.route_helpers_cx11a_a2 import model, staff_world
from tests.events.test_gallery_routes_cx11a_a2 import gallery
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.fixture
def published_world(settings, request):
    encrypted, kind = request.param
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        space, _, _, rows = staff_world(False)
    with enabled_encryption() if encrypted else override_settings(PII_ENCRYPTION_ENABLED=False):
        if encrypted:
            old = rows["snapshot"]
            with prepare_documents(rows["event"].pk):
                snapshot = model("SubmissionSnapshot").objects.create(submission=old.submission,
                    sequence=2, submitted_by_id=old.submitted_by_id, sealed_member_ids=old.sealed_member_ids,
                    project={"title": "Retained snapshot", "description": "Retained description", "public_requested": True},
                    content_sha256="f" * 64)
            submission = old.submission
            submission.current_snapshot = snapshot
            submission.save(update_fields=["current_snapshot"])
            model("GalleryConsent").objects.filter(event=rows["event"]).update(snapshot=snapshot)
            rows["snapshot"] = snapshot
        publication, entry, consent, _ = gallery(rows)
        if kind == "finalists":
            # A finalists-only publication must work without a results announcement.
            model("ResultPublicationState").objects.filter(event=rows["event"]).update(current_announcement=None)
            actor = rows["role"].member
            advance = model("FinalistAdvance").objects.create(event=rows["event"], source_round=rows["round"],
                target_round=rows["pairwise_round"], selection="manual", fingerprint="e" * 64, created_by=actor)
            model("JudgingFinalist").objects.create(advance=advance, snapshot=rows["snapshot"], source_rank=1)
            model("FinalistAnnouncement").objects.create(event=rows["event"], advance=advance,
                published_at=timezone.now(), published_by=actor)
        raw = model("SubmissionSnapshot").objects.values_list("project", flat=True).get(pk=rows["snapshot"].pk)
        assert is_envelope(raw) is encrypted
        yield space, rows, consent, kind


WORLDS = [(encrypted, kind) for encrypted in (False, True) for kind in ("awards", "finalists")]


def read(rows):
    cache.clear()
    target = reverse("events-programme-public-results", kwargs={"public_token": rows["event"].public_token})
    with no_writes(http=True):
        return APIClient().get(target)


@pytest.mark.parametrize("published_world", WORLDS, indirect=True)
def test_anonymous_awards_and_finalists_decrypt_only_under_public_admission(published_world):
    _, rows, _, kind = published_world
    response = read(rows)
    assert response_pair(response) == (200, None), getattr(response, "data", response.content)
    if kind == "awards":
        assert response.data["awards"] == [{"prize": rows["prize"].name, "rank": 1, "title": "Retained snapshot"}]
    else:
        assert response.data["awards"] == []
        assert response.data["finalists"] == [{"title": "Retained snapshot"}]


@pytest.mark.parametrize("published_world", WORLDS, indirect=True)
@pytest.mark.parametrize("gate", ["private", "page", "public_site", "events", "programme", "gallery", "origin"])
def test_hidden_public_results_refuse_before_any_snapshot_or_write(published_world, gate, monkeypatch):
    from apps.events.judging.ports import runtime
    space, rows, _, _ = published_world
    event = rows["event"]
    if gate == "private":
        model("Event").objects.filter(pk=event.pk).update(is_public=False)
    elif gate == "page":
        model("Event").objects.filter(pk=event.pk).update(page_state="offline")
    elif gate == "public_site":
        type(space).objects.filter(pk=space.pk).update(public_site_enabled=False)
    elif gate == "events":
        type(space).objects.filter(pk=space.pk).update(enabled_modules=[m for m in space.enabled_modules if m != "events"])
    elif gate == "programme":
        model("HackathonConfig").objects.filter(event=event).update(enabled=False)
    elif gate == "gallery":
        type(space).objects.filter(pk=space.pk).update(
            enabled_features=[key for key in space.enabled_features if key != "events.project_gallery"])
    else:
        monkeypatch.setattr("apps.makerspaces.origin_scope.object_in_staff_origin_scope", lambda *a: False)
    monkeypatch.setattr(runtime(), "snapshot", lambda *a, **kw: pytest.fail("private snapshot opened on refusal"))
    assert response_pair(read(rows)) == (404, "not_found")


@pytest.mark.parametrize("published_world", WORLDS, indirect=True)
def test_withdrawn_consent_hides_only_the_addressed_project_without_private_projection(published_world, monkeypatch):
    from apps.events.judging.ports import runtime
    _, rows, consent, kind = published_world
    type(consent).objects.filter(pk=consent.pk).update(metadata_public=False)
    monkeypatch.setattr(runtime(), "snapshot", lambda *a, **kw: pytest.fail("withdrawn snapshot was decrypted"))
    response = read(rows)
    assert response_pair(response) == (200, None)
    assert response.data["awards"] == []
    if kind == "finalists":
        assert response.data["finalists"] == []


@pytest.mark.parametrize("published_world", WORLDS, indirect=True)
def test_finalists_feature_off_hides_only_that_block_and_restores_it(published_world):
    space, rows, _, kind = published_world
    features = list(space.enabled_features)
    type(space).objects.filter(pk=space.pk).update(enabled_features=[f for f in features if f != "events.finalists"])
    hidden = read(rows)
    assert response_pair(hidden) == ((404, "not_found") if kind == "finalists" else (200, None))
    if kind == "awards":
        assert hidden.data["awards"] == [{"prize": rows["prize"].name, "rank": 1, "title": "Retained snapshot"}]
    type(space).objects.filter(pk=space.pk).update(enabled_features=features)
    restored = read(rows)
    assert response_pair(restored) == (200, None)
    if kind == "finalists":
        assert restored.data["finalists"] == [{"title": "Retained snapshot"}]
