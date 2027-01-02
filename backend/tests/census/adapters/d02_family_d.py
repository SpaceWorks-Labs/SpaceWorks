"""D02 family lane D: owner reimbursement routes, admin claim review, team-charge raise, saved-resume copy.

``HOOKS`` leave the per-route state in the world through the real writers (see d02d_claims); ``VALUES`` supply the body
facts only that state knows. Prefixes are unique across every ``d02_family_*.py`` (the loader asserts it); lane A's three
``reimbursement/claim/...`` entries moved here because these routes run on the real clock.

Only ``request/submit`` is ``HOOKS_FIRST`` + ``NO_SEED``: the default member seed would make the actor's request (and award
and claim) already, and that route submits the actor's FIRST request.
"""
from decimal import Decimal
from uuid import uuid4

from tests.census.adapters import d02b_chain as chain
from tests.census.adapters import d02d_claims as claims

MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/"
OWNER = MEMBER + "reimbursement/"
FILES = OWNER + "receipt-files/"
REVIEW = "/api/v1/admin/events/<int:pk>/reimbursements/claims/<int:claim_id>/review/"
CHARGE = "/api/v1/admin/events/<int:pk>/team-charges/<int:team_id>/raise/"
FROM_SAVED = MEMBER + "participant-resumes/from-saved/"


def _owner(builder):
    return lambda world, operation, actor: builder(world, True)


def _admin_review(world, operation, actor):
    claims.submitted(world, False)


def _drafted_with_attendance(world, operation, actor):
    claims.ended(world)
    chain.attended(world, True)
    claims.drafted(world, True)


def _team_charge(world, operation, actor):
    """A locked team (its leader owes the team fee) and the fee, set in that order so the post-commit signal that raises
    the charge on lock finds no fee yet: the route itself raises it. Mirrors tests/events/test_judging_remaining_routes_cx11a_a2
    (and the entry-fee census): a recorded debt needs no payment rail."""
    from apps.events.judging.models_options import HackathonProgrammeOptions
    event, team = world.objects["event"], world.objects["hackathon_team"]
    team.refresh_from_db()
    if team.state != "locked":
        team.state = "locked"
        team.save(update_fields=["state"])
    if not HackathonProgrammeOptions.objects.filter(event=event).exists():
        HackathonProgrammeOptions.objects.create(event=event, team_fee=Decimal("12"))
    if "payments" in world.space.enabled_modules:
        world.space.enabled_modules = [key for key in world.space.enabled_modules if key != "payments"]
        world.space.save(update_fields=["enabled_modules"])


def _saved_resume(world, operation, actor):
    """The account's saved résumé, as tests/events/test_submission_money_saved_cx11a_a4 makes it: a ready saved asset and the
    ``resume`` detail pointing at it through the real detail writer (which provisions the account key)."""
    if "d02d_saved" in world.objects:
        return
    from hashlib import sha256
    from django.apps import apps
    from apps.accounts.saved_details.workflow import change_detail
    content, ident = b"%PDF-D02 saved resume", uuid4().hex
    source = apps.get_model("accounts", "MemberSavedAsset").objects.create(user=world.actor,
        object_key="account/d02d-" + ident, staging_key="staging/account/d02d-" + ident,
        verification_key="verify/account/d02d-" + ident, size_bytes=len(content), sha256=sha256(content).hexdigest(),
        state="ready", scan_status="clean")
    change_detail(world.actor.pk, "resume", {"operation_id": uuid4(), "expected_version": 0,
        "value": {"asset_id": source.pk, "sha256": source.sha256}, "save_consent": True})
    world.objects["d02d_saved"] = source


HOOKS = {
    OWNER + "request/submit/": lambda world, operation, actor: claims.request_world(world),
    OWNER + "claim/": _owner(claims.ready_receipt),
    OWNER + "claim/submit/": _drafted_with_attendance,
    OWNER + "claim/appeal/": _owner(claims.rejected),
    FILES: _owner(claims.owner_claim),
    FILES + "<int:asset_id>/": _owner(claims.initiated_receipt),
    FILES + "<int:asset_id>/complete/": _owner(claims.initiated_receipt),
    REVIEW: _admin_review,
    CHARGE: _team_charge,
    FROM_SAVED: _saved_resume,
}
HOOKS_FIRST = {OWNER + "request/submit/"}
NO_SEED = {OWNER + "request/submit/"}


def _claim(world):
    claim = world.objects["claim"]
    claim.refresh_from_db()
    return claim


def _request_submit(world, operation, serializer, bindings):
    return {"expected_version": 0, "reimbursement_request": claims.request_block(world)}


def _claim_put(world, operation, serializer, bindings):
    return {"expected_version": _claim(world).version, "lines": [claims.line(world)]}


def _claim_submit(world, operation, serializer, bindings):
    return {"expected_version": _claim(world).version, "current_revision": None}


def _claim_appeal(world, operation, serializer, bindings):
    claim = _claim(world)
    return {"expected_version": claim.version, "current_revision": claim.current_revision_id,
            "statement": "D02 appeal: the receipt covers this fare."}


def _receipt_create(world, operation, serializer, bindings):
    claim = _claim(world)
    return {"expected_version": claim.version, "claim_uuid": str(claim.uuid), "question_id": "receipt",
            "filename": "d02-receipt.pdf", "bytes": 1024, "mime": "application/pdf"}


def _receipt_asset(world, operation, serializer, bindings):
    asset = world.objects["d02d_receipt"]
    asset.refresh_from_db()
    facts = {"expected_version": asset.version}
    if operation.path.endswith("complete/"):
        facts["generation"] = asset.generation
    return facts


def _review(world, operation, serializer, bindings):
    """The finance decision (mode=decide) of the submitted claim: the keyed, state-changing branch of the review route."""
    from apps.event_reimbursements.attendance import current_registration
    claim, pool = _claim(world), world.objects["pool"]
    pool.refresh_from_db()
    registration = current_registration(world.objects["grant_request"])
    registration.refresh_from_db()
    entry = claim.current_revision.lines.get()
    return {"mode": "decide", "expected_version": claim.version, "expected_pool_version": pool.version,
            "claim_revision_id": claim.current_revision_id, "expected_decision_sequence": claim.decisions.count(),
            "expected_obligation_version": None, "outcome": "approved",
            "line_decisions": [{"line_uuid": str(entry.line_uuid), "approved_minor": entry.converted_minor,
                                "reason_code": "approved"}],
            "eligibility_revision": registration.attendance_revision, "reason_code": "approved", "note": "D02 approved"}


def _charge(world, operation, serializer, bindings):
    return {"expected_version": 0}  # team_charges.raise_now: idempotent, "expected_version 0"


def _from_saved(world, operation, serializer, bindings):
    from apps.accounts.saved_details.models import MemberSavedDetail
    detail = MemberSavedDetail.objects.get(user_id=world.actor.pk, field_key="resume", deleted_at__isnull=True)
    return {"saved_asset_id": world.objects["d02d_saved"].pk, "saved_detail_version": detail.version}


VALUES = {
    OWNER + "request/submit/": _request_submit,
    OWNER + "claim/": _claim_put,
    OWNER + "claim/submit/": _claim_submit,
    OWNER + "claim/appeal/": _claim_appeal,
    FILES: _receipt_create,
    FILES + "<int:asset_id>/": _receipt_asset,
    FILES + "<int:asset_id>/complete/": _receipt_asset,
    REVIEW: _review,
    CHARGE: _charge,
    FROM_SAVED: _from_saved,
}
