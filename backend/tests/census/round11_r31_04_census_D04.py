"""Round 31 shard 04 (decisions 627, 760, 1012): profile photos and form prefill, real function bodies.

* ``profile_photos/selection_workflow.select``        (persisted, New York host space) a consenting selection stamps ``consented_at = now`` and clears ``revoked_at``; withdrawing consent stamps
                                                      ``revoked_at = now`` and clears ``consented_at`` - the exact instant, never a rounded or UTC-day value
* ``profile_photos/views_public.PublicCardPhotoView.get``  (collaborators doubled) the byte stream is bounded to ``now + 2 elapsed minutes`` whatever the tenant day
* ``contracts/prefill_registration.EventPrefillContexts.resolve``  (stage_world, registered participant, schema-v2 form) ``as_of_date`` is the event START's date in the EVENT's own zone: one microsecond before
                                                      the next local midnight it is still the scenario day, from the midnight it is the next day (UTC differs in every scenario)
* ``staged_forms/prefill_provider.resolve_context``   (stage_world, real response) the same event-zone ``as_of_date``, and ``locked`` flips at ``effective_due_at <= now`` (open one microsecond before)
"""
import hashlib
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.round11_r23_world_stage_census_D04 import DAY, assign, freeze, outer, stage_world
from tests.census.scenarios_census_D04 import EDGE, key


def select_photo(case, patch):
    from apps.events.profile_photos.models import EventMemberPresentation
    from apps.events.profile_photos.selection_workflow import select, source_revision
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.models_profiles import MemberProfile
    from tests.events.checkin_helpers import add_membership, make_event, make_member, make_space, register
    end = case.bounds[1]
    host, source = make_space("r31-host-" + uuid4().hex[:8]), make_space("r31-src-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=host.pk).update(timezone="America/New_York")
    event, member = make_event(host), make_member(host)
    register(event, member)
    profile = MemberProfile.objects.create(membership=add_membership(source, member), avatar_key=f"member/{source.pk}/portrait.png")
    version = 0
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        values = dict(operation_id=uuid4(), expected_version=version, profile_id=profile.pk, membership_id=profile.membership_id,
                      source_revision=source_revision(profile), public_card_consent=False, public_card_scopes=[])
        for consent in (True, False):  # grant, then withdraw, at the same clock instant
            result = select(event.pk, actor=member, **{**values, "print_photo_consent": consent, "operation_id": uuid4(), "expected_version": version})
            version = result["version"]
            row = EventMemberPresentation.objects.get(pk=result["id"])
            assert (row.consented_at, row.revoked_at) == ((at, None) if consent else (None, at)), (case.name, at, consent)


def public_photo(case, patch):
    from apps.events.credentials import streaming
    from apps.events.profile_photos import views_public as module
    from apps.makerspaces import public_profile_access
    end, bounded = case.bounds[1], []
    stamp = "2024-01-01T00:00:00Z"
    profile = NS(avatar_key="member/1/portrait.png", updated_at=NS(isoformat=lambda: "2024-01-01T00:00:00+00:00"))
    card = NS(public_id="card-1", scope="team", presentation=NS(event=NS(makerspace_id=1), refresh_from_db=lambda: None), refresh_from_db=lambda: None)
    cards = NS(filter=lambda **kw: NS(first=lambda: card))
    patch.setattr(module, "EventMemberCard", NS(objects=NS(select_related=lambda *names: cards)))
    patch.setattr(public_profile_access, "_request_tenant_ids", lambda request: [])
    patch.setattr(module, "public_profile", lambda presentation, scope: (profile,))
    patch.setattr(module, "prepare_photo", lambda row: NS(pixels=b"png", source_revision=stamp, source_key_digest=hashlib.sha256(profile.avatar_key.encode()).hexdigest()))
    patch.setattr(streaming, "private_bytes", lambda request, content, **kw: bounded.append(kw["expires_at"]) or "streamed")
    for at in (end - EDGE, end, end + EDGE):
        del bounded[:]
        freeze(patch, at)
        assert module.PublicCardPhotoView().get(NS(), "token", "card-1") == "streamed", case.name
        assert bounded == [at + timedelta(minutes=2)], (case.name, at)


def _schema():
    return {"schema_version": 2, "form_id": str(uuid4()), "revision": 1,
            "questions": [{"id": "answer", "type": "short_text", "label": "Answer", "required": True}]}


def _expected_date(case, at):
    return case.date + (timedelta(days=1) if at >= case.bounds[1] else timedelta())


def registration_prefill(case, patch):
    from apps.events.contracts.prefill_registration import EventPrefillContexts
    from apps.events.models import Event
    w = stage_world(case, patch)
    Event.objects.filter(pk=w.event.pk).update(custom_form=_schema())
    for at in (w.end - EDGE, w.end, w.end + EDGE):
        Event.objects.filter(pk=w.event.pk).update(starts_at=at)
        freeze(patch, at)
        context = EventPrefillContexts().resolve(actor_id=w.owner.pk, selector={"event_id": w.event.pk, "makerspace_id": w.space.pk, "subject_kind": "registration"})
        assert (context.as_of_date, context.locked) == (_expected_date(case, at), False), (case.name, at)


def stage_prefill(case, patch):
    from apps.events.models import Event
    from apps.events.staged_forms.prefill_provider import resolve_context
    w = stage_world(case, patch)
    with outer(w) as (event, locks):
        assignment = assign(w, locks, w.end - 10 * DAY, w.end)
    response = assignment.response
    for at in (w.end - EDGE, w.end, w.end + EDGE):
        Event.objects.filter(pk=w.event.pk).update(starts_at=at)
        freeze(patch, at)
        context = resolve_context(actor_id=w.owner.pk, selector={"event_id": w.event.pk, "makerspace_id": w.space.pk, "subject_id": response.pk})
        assert (context.as_of_date, context.locked) == (_expected_date(case, at), at >= w.end), (case.name, at)


CASES = {key("events.profile_photos.selection_workflow", "select"): select_photo,
         key("events.profile_photos.views_public", "PublicCardPhotoView.get"): public_photo,
         key("events.contracts.prefill_registration", "EventPrefillContexts.resolve"): registration_prefill,
         key("events.staged_forms.prefill_provider", "resolve_context"): stage_prefill}
DATABASE_CASES = {k for k in CASES if "views_public" not in k}
