"""Round 25 shard 09 (decisions 627, 760): judging provider values over a real persisted team asset on the CX world (``round11_r23_world_cx.cx_world``), New York space.

* ``submissions.snapshot_assets.require_ready_for_snapshot``  a ready asset may be sealed into a snapshot only while ``expires_at > now``: at the instant it is ``asset_not_ready`` (409), as for an ``expired_at`` asset
* ``judging.provider_values.ProgrammeValues.public_asset``  an asset reads as ``expired`` once ``expires_at <= now`` (INCLUSIVE: an asset expiring AT the clock is gone), ``expired_at`` wins whenever it is set,
                                                            otherwise it keeps its stored state
"""
from uuid import uuid4

from tests.census.round11_r23_world_cx_census_D04 import cx_world, freeze, probes
from tests.census.scenarios_census_D04 import key


def _asset(w, **values):
    from apps.events.submissions.models_assets import SubmissionAsset
    token = uuid4().hex
    return SubmissionAsset.objects.create(
        event=w.event, submission=w.rows["submission"], team=w.rows["team"], kind="image", original_filename="census.png", extension="png", subtype="png",
        declared_mime="image/png", declared_bytes=1, effective_cap=1, reserved_bytes=1, uploaded_by=w.actor, staging_key="r25/" + token + "/s",
        verification_key="r25/" + token + "/v", object_key="r25/" + token + "/o", canonical_mime="image/png", actual_bytes=1, **{"state": "uploading", **values})


def public_asset(scenario, patch):
    from apps.events.judging.provider_values import ProgrammeValues
    with cx_world(scenario, patch, plain=True) as w:
        end = w.end
        row = _asset(w, expires_at=end)
        gone = _asset(w, expired_at=end, expires_at=None)
        for at, expired in zip(probes(scenario)[1], (False, True, True), strict=True):
            freeze(patch, at)
            got = ProgrammeValues().public_asset(event_id=w.event.pk, asset_id=row.pk)
            assert got["state"] == ("expired" if expired else "uploading"), (scenario.name, at, got)
            assert got["bytes"] == 1 and got["mime"] == "image/png" and got["id"] == row.pk, (scenario.name, at, got)
            assert ProgrammeValues().public_asset(event_id=w.event.pk, asset_id=gone.pk)["state"] == "expired", (scenario.name, at)


def snapshot_ready(scenario, patch):
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.snapshot_assets import require_ready_for_snapshot
    with cx_world(scenario, patch, plain=True) as w:
        shape = dict(state="ready", ready_at=w.end, sha256="a" * 64, scan_status="skipped")
        row, gone = _asset(w, expires_at=w.end, **shape), _asset(w, expired_at=w.end, expires_at=None, state="expired")
        for at, ready in zip(probes(scenario)[1], (True, False, False), strict=True):
            freeze(patch, at)
            args = dict(owner_team_id=w.rows["team"].pk, event_id=w.event.pk)
            try:
                got, error = require_ready_for_snapshot(asset_ids=(row.pk,), **args), None
            except SubmissionError as exc:
                got, error = None, exc
            if ready:
                assert error is None and got == (row.pk,), (scenario.name, at, error)
            else:
                assert error is not None and (error.code, error.status) == ("asset_not_ready", 409), (scenario.name, at, error)
            try:
                require_ready_for_snapshot(asset_ids=(gone.pk,), **args)
                raise AssertionError("an expired asset is never ready")
            except SubmissionError as exc:
                assert exc.code == "asset_not_ready", (scenario.name, at)


CASES = {
    key("events.judging.provider_values", "ProgrammeValues.public_asset"): public_asset,
    key("events.submissions.snapshot_assets", "require_ready_for_snapshot"): snapshot_ready,
}
DATABASE_CASES = set(CASES)
