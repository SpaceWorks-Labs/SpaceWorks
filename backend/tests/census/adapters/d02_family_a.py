"""D02 family lane A: /api/v1/member/makerspaces/<id>/events/<pk>/... (member-side event routes).

Each builder names the aggregate whose ``version`` the route really compares, so the factory body carries that
version instead of the parent Event's (the 'stale_version ... current_version' 409s). Rows are the ones the
real writers already built in the world; nothing is inserted here.
"""
MEMBER = "/api/v1/member/makerspaces/<int:makerspace_id>/events/<int:pk>/"


def _held(world, label):
    rows = [row for row in world.objects.values()
            if getattr(getattr(row, "_meta", None), "label", None) == label]
    return rows[0] if len(rows) == 1 else None


def _version_of(world, *labels, default=None):
    def supplier():
        for label in labels:
            row = world.objects.get(label) or _held(world, label)
            if row is not None and getattr(row, "pk", None) is not None:
                row.refresh_from_db()
                return row.version
        return default
    world.objects["d02_expected_version"] = supplier


def _grant(label):
    def build(world, operation, actor):
        # Prefix routing also reaches receipt-files/...; those routes do not version this aggregate.
        if operation.path.rstrip("/").rsplit("/", 1)[-1] not in {"reimbursement", "withdraw", "accept", "decline",
                                                                  "claim", "submit", "appeal"}:
            return
        _version_of(world, label)
    return build


def _grant_at(stage, label):
    """HOOKS_FIRST + NO_SEED: withdraw acts on an undecided request, accept/decline on an offered (unanswered) award.

    The default member seed answers the offer and opens the claim, after which both refuse (request_not_withdrawable,
    award_offer_closed); the chain stops at the state the route needs, through the same real writers."""
    def build(world, operation, actor):
        from tests.census.adapters.d07_grant_rows import grant_rows
        from tests.census.adapters.d07_reimbursement_rows import reimbursement_rows
        grant_rows(world, reimbursement_rows(world), as_member=True, stage=stage)
        _version_of(world, label)
    return build




def _stage_assignment(world, operation, actor):
    _version_of(world, "stage_assignment")


def _stage_asset(world, operation, actor):
    """An owned ``initiated`` upload built as stage_file.create builds it. Generic provenance finds a sampled asset already
    pointed at the world's response, a state only attach_locked produces (on ``attached``) and that delete refuses 423."""
    from datetime import timedelta
    from uuid import uuid4
    from django.conf import settings
    from django.utils import timezone
    from apps.events.staged_forms.upload_models import StageFileCleanup, StageFormAsset
    if "d02a_stage_asset" not in world.objects:
        row, event = world.objects["stage_assignment"], world.objects["event"]
        prefix, until = f"event-stage/{event.makerspace_id}/{event.pk}/{uuid4().hex}", timezone.now() + timedelta(hours=24)
        asset = StageFormAsset.objects.create(event=event, assignment=row, owner_member=world.actor,
            form_revision=row.pinned_form_revision, question_id="d02", expected_bytes=128, declared_mime="application/pdf",
            original_filename="d02.pdf", staging_key=prefix + "/staging", object_key=prefix + "/final",
            scanner_policy="skip", expires_at=until, retention_days_snapshot=365)
        StageFileCleanup.objects.create(source_asset_id=asset.pk, tenant_id=event.makerspace_id, event_id_snapshot=event.pk,
            bucket=settings.AWS_STORAGE_BUCKET_NAME, staging_key=asset.staging_key, object_key=asset.object_key,
            not_before=until, next_attempt_at=until)
        world.objects["d02a_stage_asset"] = world.objects["events.StageFormAsset"] = asset
    _version_of(world, "events.StageFormAsset", default=None)


REQUEST, AWARD, CLAIM = ("event_reimbursements.GrantRequest", "event_reimbursements.GrantAward",
                         "event_reimbursements.ReimbursementClaim")
HOOKS = {
    MEMBER + "reimbursement/": _grant(REQUEST),
    MEMBER + "reimbursement/request/withdraw/": _grant_at("requested", REQUEST),
    MEMBER + "reimbursement/award/accept/": _grant_at("offered", AWARD),
    MEMBER + "reimbursement/award/decline/": _grant_at("offered", AWARD),
    # reimbursement/claim/, claim/submit/ and claim/appeal/ moved to d02_family_d (real-clock claim scenarios).
    MEMBER + "stage-forms/<int:stage_form_id>/files/": _stage_assignment,
    MEMBER + "stage-forms/<int:stage_form_id>/files/<int:asset_id>/": _stage_asset,
}
_UNANSWERED = {MEMBER + "reimbursement/request/withdraw/", MEMBER + "reimbursement/award/accept/",
               MEMBER + "reimbursement/award/decline/"}
HOOKS_FIRST = _UNANSWERED
NO_SEED = _UNANSWERED
