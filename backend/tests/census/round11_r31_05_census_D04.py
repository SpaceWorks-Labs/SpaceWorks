"""Round 31 shard 05 (decisions 627, 760, 1012): hackathon-programme submissions, REAL function bodies with only the collaborators around the clock doubled (no database).

* ``boundary_runtime.ProgrammeBoundary.preflight`` / ``.roster``  team eligibility is asked at the frozen ``now`` (the valid-until window itself is decided in ``admission_workflow``)
* ``asset_workflow.asset_command``     delete / abort stamp ``expired_at`` once (an earlier stamp is kept), ``last_activity_at = now`` and queue the work row at ``now``
* ``stage_promotion.promote_next``     refused ``next_stage_open`` from the following stage's ``opens_at`` on (``now >= opens_at``); one microsecond earlier it goes on
* ``gallery_projection.project_entry`` project files read ``expired`` from ``expires_at`` on (``expires_at <= now``), one microsecond earlier they do not
* ``gallery_projection.asset_download.authorize``  the public download is ``asset_expired`` 410 from ``expires_at`` on, served one microsecond earlier
* ``gallery_workflow.hide.run``        hiding stamps ``hidden_at = now`` exactly; unhiding clears it
* ``views_projects.ProjectView.get``   the ``save`` action is offered through the team cutoff INCLUSIVE (``now <= cutoff``)
* ``workflow._snapshot``               an asset with ``expires_at <= now`` makes the snapshot ``asset_not_ready`` (409); one microsecond earlier the content checks go on

"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_SUB = "events.submissions."


class Reached(Exception):
    """Raised by a double placed just after the clock check: its being raised proves the check passed."""


def _code(call):
    try:
        call()
    except Reached:
        return "ok"
    except Exception as error:
        detail = getattr(error, "detail", None)
        return getattr(error, "code", None) or (detail.get("code") if isinstance(detail, dict) else None) or type(error).__name__
    return "returned"


def _locked(context):
    @contextmanager
    def locked(**kwargs):
        yield context
    return NS(locked=locked, receipt=lambda **kw: None, store_receipt=lambda **kw: None, lock_roster=lambda **kw: None, invalidate_snapshot=lambda **kw: None)


def _eligibility(patch, logged):
    from apps.events.hackathons import admission_workflow
    patch.setattr(admission_workflow, "require_team_eligible", lambda **kw: logged.append(kw["at"]))


def preflight(case, patch):
    from apps.accounts import claim_sessions
    from apps.accounts.models import User
    from apps.events import event_authority
    from apps.events.hackathons import admission_transactions, team_models
    from apps.events.models import Event
    from apps.events.submissions.boundary_runtime import ProgrammeBoundary
    end, logged = case.bounds[1], []
    _eligibility(patch, logged)
    teams = NS(exists=lambda: True, filter=lambda **kw: NS(exists=lambda: True))
    patch.setattr(Event, "objects", NS(select_related=lambda *a: NS(filter=lambda **kw: NS(first=lambda: NS(pk=1, makerspace=NS())))))
    patch.setattr(User, "objects", NS(filter=lambda **kw: NS(only=lambda *a: NS(first=lambda: NS()))))
    patch.setattr(event_authority, "_active", lambda live: True)
    patch.setattr(claim_sessions, "carry_claim_context", lambda actor, live: actor)
    patch.setattr(team_models.HackathonTeam, "objects", NS(filter=lambda **kw: NS(exclude=lambda **kw2: teams)))
    patch.setattr(admission_transactions, "require_programme", lambda event: None)
    patch.setattr(ProgrammeBoundary, "require_switches", lambda self, event: None)
    boundary = object.__new__(ProgrammeBoundary)
    for at in (end - EDGE, end, end + EDGE):
        del logged[:]
        freeze(patch, at)
        boundary.preflight(actor=NS(pk=5), event_id=1, team_id=7, action="upload")
        assert logged == [at], (case.name, at)


def roster(case, patch):
    from apps.events.hackathons import team_models
    from apps.events.submissions.boundary_runtime import ProgrammeBoundary
    end, logged = case.bounds[1], []
    _eligibility(patch, logged)
    members = NS(filter=lambda **kw: NS(order_by=lambda *a: NS(values_list=lambda *a, **kw2: [4, 5])))
    team = NS(state="active", memberships=members, leader_id=4)
    patch.setattr(team_models.HackathonTeam, "objects", NS(select_for_update=lambda: NS(filter=lambda **kw: NS(first=lambda: team))))
    boundary = object.__new__(ProgrammeBoundary)
    for at in (end - EDGE, end, end + EDGE):
        del logged[:]
        freeze(patch, at)
        assert boundary.roster(1, 7, eligible=True) == ((4, 5), 4), (case.name, at)
        assert logged == [at], (case.name, at)
    del logged[:]
    boundary.roster(1, 7, eligible=False)
    assert logged == [], case.name


def asset_command(case, patch):
    from apps.events.submissions import asset_workflow as module, boundary_runtime
    end, updates = case.bounds[1], []
    asset = NS(version=1, generation=1, state="uploading", snapshot_refs=NS(exists=lambda: False), expired_at=None, last_activity_at=None,
               pk=5, work=NS(pk=9), save=lambda **kw: None)
    patch.setattr(boundary_runtime, "asset_standing", lambda **kw: None)
    patch.setattr(module, "boundary", lambda: _locked(NS(event=NS(makerspace=None))))
    patch.setattr(module, "model_for", lambda participant: NS(objects=NS(select_for_update=lambda: NS(filter=lambda **kw: NS(first=lambda: asset)))))
    patch.setattr(module, "canonical_digest", lambda body: "digest")
    patch.setattr(module, "_receipt", lambda *a: None)
    patch.setattr(module, "record", lambda *a, **kw: None)
    patch.setattr(module, "SubmissionAssetWork", NS(objects=NS(filter=lambda **kw: NS(update=lambda **values: updates.append(values)))))
    for action in ("delete", "abort", "complete"):
        for at in (end - EDGE, end, end + EDGE):
            asset.version, asset.state, asset.expired_at, asset.last_activity_at = 1, "uploading", None, None
            del updates[:]
            freeze(patch, at)
            module.asset_command(actor=NS(pk=1), event_id=1, team_id=2, asset_id=5, participant=False, operation_id="op",
                                 expected_version=1, generation=1, action=action)
            assert asset.last_activity_at == at and updates[-1]["next_attempt_at"] == at and asset.version == 2, (case.name, action, at)
            assert asset.expired_at == (at if action != "complete" else None), (case.name, action, at)
    asset.state, asset.expired_at, asset.version = "uploading", end - timedelta(days=3), 1
    freeze(patch, end)
    module.asset_command(actor=NS(pk=1), event_id=1, team_id=2, asset_id=5, participant=False, operation_id="op", expected_version=1, generation=1, action="delete")
    assert asset.expired_at == end - timedelta(days=3), case.name  # an earlier expiry stamp is never moved


def promote(case, patch):
    from apps.events.submissions import stage_promotion as module
    end = case.bounds[1]
    following = NS(position=2, opens_at=end)
    stage = NS(position=1)

    def reach(**kw):
        raise Reached
    patch.setattr(module, "boundary", lambda: _locked(NS(event=NS(pk=1, makerspace=None))))
    patch.setattr(module, "canonical_digest", lambda body: "digest")
    from apps.events import event_authority
    managers = []
    patch.setattr(event_authority, "require", lambda actor, event, permission: managers.append(permission))  # 1515f81fa
    patch.setattr(module, "SubmissionStage", NS(objects=NS(select_for_update=lambda: NS(filter=lambda **kw: NS(first=lambda: stage)))))
    patch.setattr(module, "published_shortlist", lambda row: NS(entries=NS(all=lambda: []), source_round_id=1))
    patch.setattr(module, "stages_for", lambda event_id: [stage, following])
    patch.setattr(module, "HackathonSubmission", NS(objects=NS(filter=reach)))
    values = {"operation_id": "op", "withdrawn_submission_id": 3}
    for at, want in ((end - EDGE, "ok"), (end, "next_stage_open"), (end + EDGE, "next_stage_open")):
        freeze(patch, at)
        assert _code(lambda: module.promote_next(actor=NS(pk=1), event_id=1, stage_id=1, values=values)) == want, (case.name, at)
    following.opens_at = None
    freeze(patch, end + EDGE)
    assert _code(lambda: module.promote_next(actor=NS(pk=1), event_id=1, stage_id=1, values=values)) == "ok", case.name
    assert managers == [None] * 4, "promoting publishes: every call checks the full event manager"


def project_entry(case, patch):
    from apps.events.submissions import gallery_projection as module
    end = case.bounds[1]
    snapshot = NS(expires_at=end, public_asset_ids=[], public_links=[], content_sha256="x", answers=[])
    consent = NS(items=NS(filter=lambda **kw: []), version=1)
    entry = NS(public_id="e1", title="T", description="D", event_id=1, event=NS(public_token="tok"), assets=NS(all=lambda: []), links=NS(all=lambda: []))
    patch.setattr(module, "live_entry", lambda row, **kw: (snapshot, consent))
    patch.setattr(module, "_member_cards", lambda snap: [])
    for expires, wanted in ((end, ("withdrawn", "expired", "expired")), (None, ("withdrawn",) * 3)):
        snapshot.expires_at = expires
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            freeze(patch, at)
            assert module.project_entry(entry)["files_state"] == want, (case.name, expires, at)


def asset_download(case, patch):
    from apps.events.submissions import gallery_projection as module
    end = case.bounds[1]
    item = NS(entry=NS(snapshot_id=3), asset_id=7, consent_generation=1)
    snapshot = NS(public_asset_ids={7}, expires_at=end)
    consent = NS(items=NS(filter=lambda **kw: NS(exists=lambda: True)))
    patch.setattr(module, "public_event", lambda **kw: NS(pk=1))
    patch.setattr(module, "GalleryEntryAsset", NS(objects=NS(select_related=lambda *a: NS(filter=lambda **kw: NS(first=lambda: item)))))
    patch.setattr(module, "live_entry", lambda entry, **_more: (snapshot, consent))
    patch.setattr(module, "runtime", lambda: NS(stream_asset=lambda **kw: "streamed"))
    for at, want in ((end - EDGE, "returned"), (end, "asset_expired"), (end + EDGE, "asset_expired")):
        freeze(patch, at)
        got = _code(lambda: module.asset_download("tok", "pid", request=NS()))
        assert got == want, (case.name, at, got)
    snapshot.expires_at = None
    freeze(patch, end + EDGE)
    assert _code(lambda: module.asset_download("tok", "pid", request=NS())) == "returned", case.name


def hide(case, patch):
    from apps.events.judging import boundary as judging_boundary  # noqa: F401  (module the workflow imports from)
    from apps.events.submissions import gallery_projection, gallery_workflow as module
    end, wanted = case.bounds[1], {}
    entry = NS(hidden_at=None, hidden_reason=None)

    @contextmanager
    def mutation(*a, **kw):
        yield NS(pk=1, makerspace_id=1), None
    patch.setattr(module, "validated", lambda cls, data: {"expected_version": 1, "hidden": wanted["hidden"], "reason": "why"})
    patch.setattr(module, "mutation", mutation)
    patch.setattr(module, "owned", lambda model, event_id, entry_id, expected: entry)
    patch.setattr(module, "JudgingReason", NS(objects=NS(create=lambda **kw: "reason")))
    patch.setattr(module, "changed", lambda *a, **kw: "changed")
    patch.setattr(module, "command", lambda event, actor, values, path, run: run())
    patch.setattr(gallery_projection, "live_entry", lambda row, **kw: None)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        for hidden in (True, False):
            wanted["hidden"] = hidden
            assert module.hide(1, 2, actor=NS(pk=1), data={}) == "changed"
            assert entry.hidden_at == (at if hidden else None), (case.name, at, hidden)


def project_get(case, patch):
    from apps.events.submissions import requirements, stage_runtime, views_projects as module
    end = case.bounds[1]
    project = NS(**{**{name: "" for name in module.PROJECT_FIELDS}, "state": "draft", "version": 1, "current_snapshot_id": None, "links_version": 1, "pk": 4,
                    "links": NS(filter=lambda **kw: NS(values=lambda *a: []))})
    context = NS(member_ids=(1, 2), leader_id=2)
    patch.setattr(module, "boundary", lambda: _locked(context))
    patch.setattr(module, "HackathonSubmission", NS(objects=NS(filter=lambda **kw: NS(first=lambda: project))))
    patch.setattr(requirements, "descriptor", lambda ctx: {})
    patch.setattr(stage_runtime, "team_cutoff", lambda ctx: end)
    for at, saves in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        freeze(patch, at)
        actions = module.ProjectView().get(NS(user=NS(pk=2)), 1, 3).data["allowed_actions"]
        assert ("save" in actions) is saves and "submit" in actions and "withdraw" in actions, (case.name, at, actions)
        member = module.ProjectView().get(NS(user=NS(pk=1)), 1, 3).data["allowed_actions"]
        assert ("save" in member) is saves and "submit" not in member, (case.name, at, member)


def snapshot(case, patch):
    from apps.events.submissions import stage_submit, workflow as module

    def reach(*a, **kw):
        raise Reached
    end = case.bounds[1]
    asset = NS(pk=1, state="ready", scan_status="clean", team_id=3, event_id=4, expired_at=None, expires_at=end)
    project = NS(public_asset_ids=[], asset_ids=[1], title="T", ai_declaration=True, reuse_declaration=True,
                 assets=NS(select_for_update=lambda: NS(filter=lambda **kw: NS(order_by=lambda *a: [asset]))),
                 links=NS(filter=lambda **kw: NS(order_by=lambda *a: [])), links_version=1)
    context = NS(team_id=3, event=NS(pk=4), member_ids=(1,))
    patch.setattr(module, "_canonical_project", lambda *a, **kw: {})
    patch.setattr(module, "validate_project_patch", lambda document: None)
    patch.setattr(stage_submit, "check_content", reach)
    for expires, wanted in ((end, ("ok", "asset_not_ready", "asset_not_ready")), (None, ("ok",) * 3)):
        asset.expires_at = expires
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            got = _code(lambda: module._snapshot(NS(pk=1), project, context, NS(), at, False, None, stage=None, extension=None))
            assert got == want, (case.name, expires, at, got)


CASES = {
    key(_SUB + "boundary_runtime", "ProgrammeBoundary.preflight"): preflight,
    key(_SUB + "boundary_runtime", "ProgrammeBoundary.roster"): roster,
    key(_SUB + "asset_workflow", "asset_command"): asset_command,
    key(_SUB + "stage_promotion", "promote_next"): promote,
    key(_SUB + "gallery_projection", "project_entry"): project_entry,
    key(_SUB + "gallery_projection", "asset_download.authorize"): asset_download,
    key(_SUB + "gallery_workflow", "hide.run"): hide,
    key(_SUB + "views_projects", "ProjectView.get"): project_get,
    key(_SUB + "workflow", "_snapshot"): snapshot,
}
