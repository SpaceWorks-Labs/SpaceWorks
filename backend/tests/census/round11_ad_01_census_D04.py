"""Round 11, lane ``ad`` (decision 759): persisted-world proofs for credential and download-link expiry.

Shape: a stored row carries an absolute ``expires_at`` (or a token expiry) and the function either stamps
``now + N`` or asks whether the row is still live at ``now``. Contract (the same one the round-10 liveness
family documents): live strictly BEFORE the instant, dead AT it and after, and every "N days"/"N seconds"
is ELAPSED time, never a local calendar day, so a DST change inside the span does not move the expiry.
Rows are stored at the New York scenario day's end (the next local midnight, a different instant from the
UTC midnight in all five scenarios) and the real function runs with the clock at ``end - 1us``, ``end`` and
``end + 1us``. Expected values are literals built from UTC ``timedelta`` arithmetic, never from the product.
"""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def edges(case):
    end = case.bounds[1]
    return (end - EDGE, end, end + EDGE)


def freeze(patch, at):
    patch.setattr(timezone, "now", lambda: at)


def token_issue(case, invoke, patch):
    """``PersonalAccessToken.issue``: ``days`` is 24h * days of elapsed time from the clock, per scenario."""
    from apps.apiclients.models_tokens import PAT_PREFIX, PersonalAccessToken, digest

    world = seed_world(case.now)
    freeze(patch, case.now)
    for days in (1, 90, 365):
        row, raw = invoke(user=world.actor, name=f"census-{days}", scopes=["read"], makerspace=world.space,
                          days=days, mfa_claims={})
        stored = PersonalAccessToken.objects.get(pk=row.pk)
        assert stored.expires_at == case.now + timedelta(hours=24 * days), days  # elapsed, not local days
        assert stored.user_id == world.actor.pk and stored.makerspace_id == world.space.pk
        assert raw.startswith(PAT_PREFIX + stored.lookup + "_") and stored.token_digest == digest(raw)
        assert stored.revoked_at is None and stored.active is True


def token_active(case, invoke, patch):
    """``PersonalAccessToken.active``: live strictly before ``expires_at``; a revoked token is never live."""
    from apps.apiclients.models_tokens import PersonalAccessToken

    world, end = seed_world(case.now), case.bounds[1]
    row, _ = PersonalAccessToken.issue(user=world.actor, name="census", scopes=[], makerspace=world.space,
                                       days=1, mfa_claims={})
    PersonalAccessToken.objects.filter(pk=row.pk).update(expires_at=end)
    revoked, _ = PersonalAccessToken.issue(user=world.actor, name="census-revoked", scopes=[],
                                           makerspace=world.space, days=1, mfa_claims={})
    PersonalAccessToken.objects.filter(pk=revoked.pk).update(expires_at=end + DAY, revoked_at=case.bounds[0])
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(PersonalAccessToken.objects.get(pk=row.pk)) is live, at
        assert invoke(PersonalAccessToken.objects.get(pk=revoked.pk)) is False, at


def available_job(world, expires_at):
    from apps.data_export.models import DataExportJob

    return DataExportJob.objects.create(makerspace=world.space, requested_by=world.actor,
                                        status=DataExportJob.Status.AVAILABLE, object_key="census/" + uuid4().hex,
                                        expires_at=expires_at)


def issue_link(case, invoke, patch):
    """``issue_download_token``: an export is linkable strictly before its expiry; the link lives TTL seconds."""
    from django.conf import settings
    from django.core.exceptions import ValidationError as DjangoValidationError
    from rest_framework.exceptions import ValidationError

    from apps.data_export.models import DataExportJob

    world, end = seed_world(case.now), case.bounds[1]
    job = available_job(world, end)
    freeze(patch, end - EDGE)
    raw, link_expires = invoke(job, world.actor)
    assert link_expires == end - EDGE + timedelta(seconds=settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS)
    stored = DataExportJob.objects.get(pk=job.pk)
    assert stored.download_token_expires_at == link_expires and stored.download_issued_to_id == world.actor.pk
    assert stored.download_token_consumed_at is None and raw
    for at in (end, end + EDGE):
        freeze(patch, at)
        try:
            invoke(job, world.actor)
        except (ValidationError, DjangoValidationError):
            pass
        else:
            raise AssertionError(("expired export linked", at))
    other = available_job(seed_world(case.now), end + DAY)  # another tenant's row never changes the answer
    freeze(patch, end)
    assert invoke(other, world.actor)[1] == end + timedelta(seconds=settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS)


def consume_link(case, invoke, patch):
    """``consume_download_token``: a link works strictly before its expiry, exactly once, for its own token."""
    from apps.data_export.models import DataExportJob
    from apps.data_export.services import DownloadTokenError, _token_digest

    world, end = seed_world(case.now), case.bounds[1]
    job = available_job(world, end + DAY)
    token = "census-token"

    def arm():
        DataExportJob.objects.filter(pk=job.pk).update(
            download_token_digest=_token_digest(token), download_token_expires_at=end,
            download_token_consumed_at=None, download_issued_to=world.actor)

    def refused(at, raw, consumed_at=None):
        """The call raises and leaves ``download_token_consumed_at`` exactly as it was."""
        freeze(patch, at)
        try:
            invoke(job.pk, raw)
        except DownloadTokenError:
            return DataExportJob.objects.get(pk=job.pk).download_token_consumed_at == consumed_at
        return False

    arm()
    freeze(patch, end - EDGE)
    assert invoke(job.pk, token).pk == job.pk
    assert DataExportJob.objects.get(pk=job.pk).download_token_consumed_at == end - EDGE
    assert refused(end - EDGE, token, end - EDGE)  # single use: the first consumption instant is kept
    for at in (end, end + EDGE):
        arm()
        assert refused(at, token), at
    arm()
    assert refused(end - EDGE, "census-wrong"), "wrong token"
    assert refused(end - EDGE, "") is True


_WITNESSES = (
    ("apiclients.models_tokens", "PersonalAccessToken.issue", token_issue),
    ("data_export.services", "issue_download_token", issue_link),
    ("data_export.services", "consume_download_token", consume_link),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


def active_adapter(operation):
    """``active`` is a property: the witness reads it off the row, so the dispatcher is bypassed."""
    def run(scenario, patch):
        token_active(scenario, lambda row: row.active, patch)
    return run


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
CASES[key("apiclients.models_tokens", "PersonalAccessToken.active")] = active_adapter(
    key("apiclients.models_tokens", "PersonalAccessToken.active"))
DATABASE_CASES = set(CASES)
