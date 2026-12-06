"""Disabled queued cutouts retain every column and resume through the real worker (517/537)."""
from io import BytesIO

import pytest
from django.apps import apps
from PIL import Image

from apps.card_designs import cutouts
from apps.evidence import storage
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world
from tests.parity_0120.bg_eraser.conftest import set_photo

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_events]


@pytest.mark.parametrize("kind,key", [("member_card", "membership"), ("member_card", "cards.photo_cutout"),
    ("event_card", "events"), ("event_card", "events.id_cards"), ("event_card", "cards.photo_cutout")])
def test_queued_cutout_skips_off_without_attempt_or_audit_and_resumes_same_job(kind, key, monkeypatch):
    space, _, _, rows = world(False)
    actor = rows["role"].member
    photo = BytesIO()
    Image.new("RGB", (2, 2), "white").save(photo, format="PNG")
    png = photo.getvalue()
    objects, provider_calls = {}, []

    class Store:
        def get_object(self, **kwargs):
            return {"Body": BytesIO(png)}

        def put_object(self, **kwargs):
            objects[kwargs["Key"]] = (kwargs["Body"], kwargs["ContentType"])

    monkeypatch.setattr(storage, "_client", lambda: Store())
    def remove(config, data, mime):
        provider_calls.append((config.scope, data, mime))
        return png, 2, 2
    monkeypatch.setattr(cutouts.client, "remove_background", remove)
    provider = apps.get_model("card_designs", "PlatformImageAdapter")()
    provider.provider_url = "https://eraser.example.org"
    provider.set_secret("worker-switch-local-secret")
    provider.save()
    if kind == "member_card":
        card = apps.get_model("makerspaces", "MemberCard").objects.create(makerspace=space,
            membership=rows["membership"], card_number=992)
        set_photo(card, f"member-cards/{space.pk}/queued", content_type="image/png")
    else:
        card = apps.get_model("events", "EventIdCard").objects.create(makerspace=space,
            event=rows["event"], registration=rows["registration"], valid_until=rows["event"].ends_at,
            photo_object_key=f"card-photos/{space.pk}/queued")
    completed_job = cutouts.request(actor, kind, card)
    assert cutouts.run(completed_job.pk) is None
    completed_job.refresh_from_db()
    assert (completed_job.state, completed_job.attempts, completed_job.width, completed_job.height) == ("done", 1, 2, 2)
    completed = type(completed_job).objects.filter(pk=completed_job.pk).values().get()
    if kind == "member_card":
        from tests.accounts.account_factories import make_membership
        card = apps.get_model("makerspaces", "MemberCard").objects.create(makerspace=space,
            membership=make_membership(actor, space), card_number=993)
        set_photo(card, f"member-cards/{space.pk}/second-queued", content_type="image/png")
    else:
        registration = apps.get_model("events", "EventRegistration").objects.create(event=rows["event"],
            member=actor, name="Second worker subject", email="second-worker@example.test", phone="1234567890")
        card = type(card).objects.create(makerspace=space, event=rows["event"], registration=registration,
            valid_until=rows["event"].ends_at, photo_object_key=f"card-photos/{space.pk}/second-queued")
    job = cutouts.request(actor, kind, card)
    assert (job.state, job.attempts, job.finished_at) == ("queued", 0, None)
    logs = apps.get_model("audit", "AuditLog").objects.filter(makerspace=space,
        action__startswith="card.photo_cutout_").order_by("pk")
    assert list(logs.values_list("action", "actor_id", "target_id")) == [
        ("card.photo_cutout_requested", actor.pk, str(completed_job.pk)),
        ("card.photo_cutout_done", actor.pk, str(completed_job.pk)),
        ("card.photo_cutout_requested", actor.pk, str(job.pk))]
    retained = type(job).objects.filter(pk=job.pk).values().get()
    history = list(logs.values())
    before = domain_snapshot()
    field, original = disable(space, key)
    with no_writes():
        assert cutouts.run(job.pk) is None
        assert cutouts.run(job.pk) is None
        # Exercise the locked gate independently, after the outer early return.
        assert cutouts._claim(job.pk) is None
    assert type(job).objects.filter(pk=job.pk).values().get() == retained
    assert list(logs.values()) == history
    assert domain_snapshot() == before
    assert provider_calls == [("platform", png, "image/png")]
    assert objects == {completed_job.cutout_key: (png, "image/png")}
    assert type(completed_job).objects.filter(pk=completed_job.pk).values().get() == completed
    restore(space, field, original)
    assert cutouts.run(job.pk) is None
    job.refresh_from_db()
    assert (job.state, job.attempts, job.error_code, job.source_key, job.width, job.height) == (
        "done", 1, "", card.photo_object_key, 2, 2)
    assert job.finished_at is not None
    assert objects == {completed_job.cutout_key: (png, "image/png"), job.cutout_key: (png, "image/png")}
    assert provider_calls == [("platform", png, "image/png")] * 2
    assert type(completed_job).objects.filter(pk=completed_job.pk).values().get() == completed
    card.refresh_from_db()
    assert card.photo_object_key == retained["source_key"]
    assert list(logs.values_list("action", "actor_id", "target_id")) == [
        ("card.photo_cutout_requested", actor.pk, str(completed_job.pk)),
        ("card.photo_cutout_done", actor.pk, str(completed_job.pk)),
        ("card.photo_cutout_requested", actor.pk, str(job.pk)), ("card.photo_cutout_done", actor.pk, str(job.pk))]
    done = domain_snapshot()
    with no_writes():
        assert cutouts.run(job.pk) is None
    assert domain_snapshot() == done
    assert len(provider_calls) == 2
