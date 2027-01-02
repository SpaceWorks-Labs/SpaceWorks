"""Live invitation, token and export deadline boundaries."""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def staff_invitation(invoke, case, patch):
    from apps.accounts.models import StaffInvitation
    from apps.audit.models import AuditLog

    world, end = seed_world(case.now), case.bounds[1]
    freeze(patch, end - timedelta(days=1))
    args = {"email": "d04-invitation@example.test", "roles": ["inventory_manager"], "expires_in_days": 1}
    row, raw = invoke(world.actor, world.space.pk, **args)
    assert raw and row.expires_at == end

    freeze(patch, end - EDGE)
    live, replay = invoke(world.actor, world.space.pk, **args)
    assert (live.pk, replay, live.revoked_at, live.expires_at) == (row.pk, "", None, end)

    freeze(patch, end)
    new, replacement = invoke(world.actor, world.space.pk, **args)
    assert new.pk != row.pk and replacement and replacement != raw
    assert new.expires_at == end + timedelta(days=1)
    row.refresh_from_db()
    assert row.revoked_at == end
    audit = AuditLog.objects.get(makerspace=world.space, action="staff_invitation.revoked", target_id=str(row.pk))
    assert audit.meta == {"reason": "expired"}

    freeze(patch, end + EDGE)
    live, replay = invoke(world.actor, world.space.pk, **args)
    assert (live.pk, replay) == (new.pk, "")
    assert StaffInvitation.objects.filter(makerspace=world.space, revoked_at__isnull=True).count() == 1


def access_tokens(invoke, case, patch):
    from apps.apiclients.models_tokens import PersonalAccessToken
    from tests.accounts.account_factories import make_staff

    world, end = seed_world(case.now), case.bounds[1]
    peer = make_staff(world.space, username=f"{world.space.slug}-peer")

    def token(user, name, expires):
        row, _ = PersonalAccessToken.issue(user=user, name=name, scopes=[], makerspace=world.space, days=1, mfa_claims={})
        PersonalAccessToken.objects.filter(pk=row.pk).update(expires_at=expires)
        return row.pk

    boundary = token(world.actor, "Boundary", end)
    newer = token(world.actor, "Expired", end - timedelta(days=1))
    token(peer, "Other account", end + timedelta(days=1))
    for at, expected in ((end - EDGE, [boundary, newer]), (end, [newer, boundary]), (end + EDGE, [newer, boundary])):
        freeze(patch, at)
        response = invoke(object(), NS(user=world.actor))
        assert (response.status_code, [row["id"] for row in response.data]) == (200, expected)


def export_deadline(invoke, case, patch):
    from django.conf import settings

    end = case.bounds[1]
    patch.setattr(settings, "DATA_EXPORT_DEADLINE_SECONDS", 90)
    created = end - timedelta(minutes=2)
    assert invoke(NS(deadline_at=end, started_at=None, created_at=created)) == end
    assert invoke(NS(deadline_at=None, started_at=end - EDGE, created_at=created)) == end - EDGE + timedelta(seconds=90)
    assert invoke(NS(deadline_at=None, started_at=None, created_at=created)) == end - timedelta(seconds=30)


def export_running(invoke, case, patch):
    from apps.data_export.runner import ExportDeadlineExceeded, ExportIntegrityError

    end = case.bounds[1]
    for deadlines in ((end, end + EDGE), (end + EDGE, end)):
        row = NS(status="running", deadline_at=deadlines[0], expires_at=deadlines[1])
        freeze(patch, end - EDGE)
        assert invoke(row) is None
        for at in (end, end + EDGE):
            freeze(patch, at)
            with pytest.raises(ExportDeadlineExceeded) as refused:
                invoke(row)
            assert (refused.value.dataset, refused.value.rows_completed) == ("upload", 0)
    with pytest.raises(ExportIntegrityError, match="changed state before finalize or upload"):
        invoke(NS(status="available"))


def download_validation(error, *, fidelity=None, supersedable=False):
    def exercise(invoke, case, patch):
        from apps.backup import retention
        end = case.bounds[1]
        # c7ea070f8: a lapsed archive stays usable until a newer good one supersedes it.
        superseded = [True]
        patch.setattr(retention, "superseded_archives", lambda rows, now=None: NS(exists=lambda: superseded[0]))
        kept = NS(status="available", fidelity=fidelity, expires_at=end, download_token_digest="digest",
                  download_token_expires_at=end + timedelta(days=1), download_token_consumed_at=None, pk=1)
        superseded[0] = False
        if supersedable:
            for at in (end - EDGE, end, end + EDGE):
                assert invoke(kept, "digest", at) is None, at
        else:  # an export has no "newest good one": it ends at expires_at whatever else exists
            assert invoke(kept, "digest", end - EDGE) is None
            for at in (end, end + EDGE):
                with pytest.raises(error()) as refused:
                    invoke(kept, "digest", at)
                assert "invalid, expired, or already used" in str(refused.value)
        superseded[0] = True
        for archive, token in ((end, end + EDGE), (end + EDGE, end)):
            row = NS(pk=1, status="available", fidelity=fidelity, expires_at=archive, download_token_digest="digest",
                     download_token_expires_at=token, download_token_consumed_at=None)
            assert invoke(row, "digest", end - EDGE) is None
            for candidate, digest, at in ((row, "digest", end), (row, "digest", end + EDGE),
                                          (row, "wrong", end - EDGE), (None, "digest", end - EDGE)):
                with pytest.raises(error()) as refused:
                    invoke(candidate, digest, at)
                assert "invalid, expired, or already used" in str(refused.value)
            row.download_token_consumed_at = end - EDGE
            with pytest.raises(error()) as refused:
                invoke(row, "digest", end - EDGE)
            assert "invalid, expired, or already used" in str(refused.value)
    return exercise


def export_token_error():
    from apps.data_export.services import DownloadTokenError
    return DownloadTokenError


def backup_token_error():
    from apps.backup.services_access import DownloadTokenError
    return DownloadTokenError


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("accounts.services_staff_invitations", "issue", staff_invitation),
        ("apiclients.views_tokens", "AccessTokenListCreateView.get", access_tokens),
        ("data_export.storage", "job_deadline", export_deadline),
        ("data_export.storage", "require_running", export_running),
        ("data_export.services", "_validate_download", download_validation(export_token_error, fidelity="REDACTED")),
        ("backup.services_access", "_validate_token", download_validation(backup_token_error, supersedable=True)),
    )
}
DATABASE_CASES = {key("accounts.services_staff_invitations", "issue"), key("apiclients.views_tokens", "AccessTokenListCreateView.get")}
