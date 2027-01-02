"""Round 31 shard 07 (decisions 627, 760, 1012): ``staged_forms/upload_reads`` member path, REAL function bodies with the standing collaborators doubled (no database).

* ``upload_reads.authorize``  a stage file reads while ``now < expires_at`` (410 ``stage_file_expired`` at the instant); no expiry never expires
* ``upload_reads.download``   the stream deadline is the sooner of the expiry and 15 ELAPSED minutes from now
"""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _stage_asset(end):
    return NS(pk=5, original_filename="upload.png", owner_member_id=1, assignment=NS(stage_form_id=2, response=NS(pk=3)),
              event=NS(makerspace=NS(), makerspace_id=1), expired_at=None, expires_at=end,
              state="ready", scan_status="clean", actual_bytes=10, object_key="o", final_version_id="", canonical_mime="image/png")


def _stage_reads(patch, asset):
    from apps.events.staged_forms import upload_reads as module
    from apps.makerspaces import guards
    from apps.presence import guard
    from apps.tenant_migration import gate_runtime
    patch.setattr(module, "member_event", lambda *a, **kw: None)
    patch.setattr(module, "StageFormAsset", NS(objects=NS(select_related=lambda *a: NS(get=lambda **kw: asset))))
    patch.setattr(guards, "require_module", lambda *a, **kw: None)
    patch.setattr(gate_runtime, "assert_write_allowed", lambda *a, **kw: None)
    patch.setattr(guard, "require_active_principal", lambda *a, **kw: None)
    return module, {"event_id": 1, "asset_id": 5, "makerspace_id": 1, "stage_form_id": 2}


def reads_authorize(case, patch):
    from apps.payments.event_payouts.errors import PayoutError
    end = case.bounds[1]
    asset = _stage_asset(end)
    module, args = _stage_reads(patch, asset)
    request = NS(user=NS(pk=1))
    for expires, wanted in ((end, ("returned", "stage_file_expired", "stage_file_expired")), (None, ("returned",) * 3)):
        asset.expires_at = expires
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            freeze(patch, at)
            if want == "returned":
                assert module.authorize(request, **args) is asset
            else:
                with pytest.raises(PayoutError) as refused:
                    module.authorize(request, **args)
                assert (refused.value.status_code, refused.value.detail["code"]) == (410, want)


def reads_download(case, patch):
    from apps.events.staged_forms import storage as stage_storage
    from apps.events.staged_forms import views_member
    end, seen = case.bounds[1], []
    asset = _stage_asset(end)
    module, args = _stage_reads(patch, asset)
    patch.setattr(stage_storage, "storage", lambda: NS(bucket="b", read_range=None))
    patch.setattr(module, "stream_private", lambda **kw: seen.append(kw["not_after"]) or iter(()))
    request = NS(user=NS(pk=1), headers={}, method="GET")

    def owner_read(event, owner, response, project):
        assert (event, owner, response) == (asset.event, request.user, asset.assignment.response)
        return project()

    patch.setattr(views_member, "owner_read", owner_read)
    quarter = timedelta(minutes=15)
    for expires, at, until in ((end, end - EDGE, end), (end, end - 2 * quarter, end - quarter), (end, end - quarter, end), (None, end, end + quarter)):
        asset.expires_at = expires
        del seen[:]
        freeze(patch, at)
        assert module.download(request, **args).status_code == 200, (case.name, expires, at)
        assert seen == [until], (case.name, expires, at, seen)


CASES = {key("events.staged_forms.upload_reads", "_require_available"): reads_authorize,
         key("events.staged_forms.upload_reads", "download"): reads_download}
