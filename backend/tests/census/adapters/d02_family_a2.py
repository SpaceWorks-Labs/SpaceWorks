"""D02 family lane A2 (1/2): the member-events routes lane A left, state seeded through the real entry points.

HOOKS here prepare state; the matching body facts live in ``d02_family_a3.VALUES`` (same prefixes, no overlap with
``d02_family_a``). Setup that needs the events admission grant goes through the member HTTP route itself (the
same entry lane C uses); rows the product has no member writer for (sponsor, ready resume) follow the pattern of
tests/events/test_sponsor_routes_cx11a_a2.py. Settings assigned below live in the fixture's override holder, so they
are discarded with the world.
"""
import base64
from uuid import uuid4

MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/"
TEAM = MEMBER + "teams/<int:team_id>/"
AWARD = MEMBER + "prize-awards/<int:award_id>/"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _last(operation):
    return operation.path.rstrip("/").rsplit("/", 1)[-1]


def _post(world, tail, body):
    event = world.objects["event"]
    path = f"/api/v1/member/makerspaces/{world.space.pk}/events/{event.pk}/{tail}"
    response = world.clients["browser"].post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=str(body.get("operation_id") or uuid4()))  # the header MUST equal operation_id
    assert response.status_code in (200, 201, 202), (path, response.status_code, getattr(response, "data", None))
    return response.data


def programme(world):
    """D07's programme rows (config, the actor's team, the published stage form) now, not after this hook.

    A draft application has not passed the 'application' stage trigger, so the stage preview in ``staged`` is empty
    for it; it is submitted only while that stage is made, then returns to the draft it was.
    """
    if "d07_programme" in world.objects:
        return
    from apps.events.models import HackathonApplication
    from tests.census.adapters.d07_workflow_rows import programme_rows
    from django.utils import timezone
    event, actor = world.objects["event"], world.actor
    held = HackathonApplication.objects.filter(event=event, member=actor, state="draft").first()
    if held is not None:
        # A submitted application has a registration (constraint ha_submitted_registration). programme_rows
        # reuses the actor's own one, so make it here when the draft has none.
        from tests.events.checkin_helpers import register
        own = held.registration or event.registrations.filter(member=actor).first() or register(event, actor)
        HackathonApplication.objects.filter(pk=held.pk).update(
            state="submitted", submitted_at=timezone.now(), registration=own)
    try:
        programme_rows(world)
    finally:
        if held is not None:
            HackathonApplication.objects.filter(pk=held.pk).update(
                state="draft", submitted_at=held.submitted_at, registration=held.registration_id)
    for key in ("application", "hackathon_application"):
        if key in world.objects:
            world.objects[key].refresh_from_db()


def _application(world, operation, actor):
    step = _last(operation)
    if operation.method == "GET":
        return
    if step in {"application", "submit"}:
        programme(world)
    elif step == "rsvp":  # accepting an offer issues the registration credential, which needs its deployment keys
        from django.conf import settings
        settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
        settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"r" * 32).decode()}
        settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"s" * 32).decode()


def _resume(world, operation, actor):
    """An owned résumé upload in the 'uploading' state: what delete, abort and complete act on."""
    if operation.method not in {"POST", "DELETE"} or operation.path.endswith(("participant-resumes/", "from-saved/")):
        return
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    made = _post(world, "participant-resumes/", {"filename": "d02-resume.pdf", "bytes": 128, "mime": "application/pdf"})
    world.objects["asset"] = HackathonParticipantAsset.objects.get(pk=made["asset_id"])


def _team_asset(world, operation, actor):
    """A team upload in 'uploading' (the real create route), for complete / parts / resume / abort."""
    if operation.method != "POST" or operation.path.endswith("assets/"):
        return
    from apps.events.submissions.models_assets import SubmissionAsset
    team = world.objects["hackathon_team"]
    made = _post(world, f"teams/{team.pk}/assets/", {"filename": "d02-slides.pptx", "mime": PPTX, "bytes": 128,
                                                    "group": "deck"})
    world.objects["asset"] = SubmissionAsset.objects.get(pk=made["asset_id"])


def _gallery_withdraw(world, operation, actor):
    """Withdrawal needs a granted consent: grant it through the leader's own route first."""
    team, project = world.objects["hackathon_team"], world.objects["submission"]
    project.refresh_from_db()
    _post(world, f"teams/{team.pk}/gallery-consent/grant/", {
        "operation_id": str(uuid4()), "expected_version": 0, "snapshot_id": project.current_snapshot_id,
        "metadata_public": True, "asset_ids": [], "link_ids": [], "consent": True})


def _leave(world):
    from apps.events.hackathons import team_lifecycle
    from apps.events.hackathons.team_models import HackathonTeamMember
    from tests.census.adapters.d02_workflow_worlds import envelope
    held = HackathonTeamMember.objects.filter(event=world.objects["event"], member=world.actor,
                                              state="active").select_related("team").first()
    if held is not None:
        team_lifecycle.leave(event_id=held.event_id, team_id=held.team_id, actor=world.actor,
                             data=envelope(held.team.version))


def _outside_every_team(world, operation, actor):
    """The caller must belong to no team. D07's programme seed re-creates the actor's team when none is active, so
    it runs first and the actor leaves after it; the recruiting team the team world made stays the addressed one."""
    if operation.path not in {MEMBER + "teams/", TEAM + "join-request/"}:
        return  # the prefix also reaches every other team route
    kept = {key: world.objects[key] for key in ("team", "hackathon_team")
            if operation.path.endswith("join-request/") and key in world.objects}
    programme(world)
    _leave(world)
    world.objects.update(kept)


def _payee_policy(world):
    from django.conf import settings
    settings.EVENT_PAYOUT_TENANT_POLICIES = {**getattr(settings, "EVENT_PAYOUT_TENANT_POLICIES", {}),
                                             str(world.space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}


def claim_body(operation_id=None):
    return {"operation_id": str(operation_id or uuid4()), "expected_version": 0, "country": "IN", "method": "upi",
            "details": {"holder_name": "D02 Winner", "upi_id": "d02winner@okbank"}}


def _prize(world, operation, actor):
    _payee_policy(world)
    if operation.path.endswith("claim/remove/"):  # removal acts on details the winner already gave
        _post(world, f"prize-awards/{world.objects['award'].pk}/claim/", claim_body())


def _sponsor_consent(world, operation, actor):
    if operation.method != "POST":
        return
    from hashlib import sha256
    from django.utils import timezone
    from apps.events.contributions.models_roles import EventSponsor
    from apps.events.judging.models_consent import ParticipantSponsorResumeConsent
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    event, content, ident = world.objects["event"], b"%PDF-1.4\nD02 resume\n%%EOF", uuid4().hex
    with boundary_tenant_write(world.space.pk):
        sponsor = EventSponsor.objects.create(event=event, makerspace=event.makerspace, label="D02 sponsor")
        asset = HackathonParticipantAsset.objects.create(
            event=event, member=actor, uploaded_by=actor, kind="resume", purpose="resume", extension="pdf",
            subtype="pdf", original_filename="d02-resume.pdf", effective_cap=1000, declared_mime="application/pdf",
            canonical_mime="application/pdf", declared_bytes=len(content), actual_bytes=len(content),
            reserved_bytes=0, charged_bytes=len(content), staging_key="d02/staging/" + ident,
            verification_key="d02/verification/" + ident, object_key="d02/final/" + ident, state="ready",
            ready_at=timezone.now(), scan_status="clean", sha256=sha256(content).hexdigest())
        world.objects.update(sponsor=sponsor, resume_asset=asset)
        if operation.path.endswith("revoke/"):
            world.objects["consent"] = ParticipantSponsorResumeConsent.objects.create(
                event=event, member=actor, sponsor=sponsor, participant_asset=asset, asset_sha256=asset.sha256,
                state="granted", disclosure_revision=sponsor.version, consented_at=timezone.now())


HOOKS = {
    MEMBER + "application/": _application,
    MEMBER + "participant-resumes/": _resume,
    TEAM + "assets/": _team_asset,
    TEAM + "gallery-consent/withdraw/": _gallery_withdraw,
    MEMBER + "teams/": _outside_every_team,
    TEAM + "join-request/": _outside_every_team,
    AWARD + "claim/": _prize,
    AWARD + "claim/remove/": _prize,
    MEMBER + "resume-consents/": _sponsor_consent,
}
