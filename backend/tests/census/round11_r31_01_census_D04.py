"""Round 31 shard 01 (decisions 627, 760, 1012): events rows whose only clock use sits behind collaborators that are doubled, REAL function bodies, no database.

* ``read_policy.EventAssetReader.authorize_read``   an asset reads while ``now < expires_at`` (strict: the instant itself is ``asset_expired`` 410); ``expired_at`` set refuses at any clock
* ``downloads.download_response``                     the stream deadline is floored to whole seconds against the asset's authority limit: 200 with a full second left, 410 from one microsecond later
* ``api_assets.resume_upload``                        a refresh stamps ``last_activity_at = now`` and re-bounds the upload deadline by the team cutoff to whole seconds (``uploads_closed`` 409 under a second)
* ``judging/pairwise_workflow.select``                the in-view window is ``now - minutes_per_view`` ELAPSED minutes (never a calendar day)
* ``mentoring/assignment_workflow.preview``           team eligibility is asked at the frozen ``now``
* ``mentoring/views_office_hours.OfficeHoursListView.get`` team eligibility is asked at the frozen ``now``
* ``services_series_templates._apply_template``      a template that unblocks an organisation audience promotes only while ``ends_at >= now`` (``services_core._may_promote`` runs for real)
* ``services_registration_admission.transition_locked``  confirm is refused from the event end on (``now >= ends_at``); a cancel records the cancellation at the frozen ``now``
* ``services_registration_admission.admit_contributor_locked``  a contributor is admitted only before the event end (``now >= ends_at`` refuses)
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)


class Reached(Exception):
    """Raised by a double placed just after the clock check: its being raised proves the check passed."""


def _code(call):
    try:
        call()
    except Reached:
        return "ok"
    except Exception as error:  # SubmissionError / ProgrammeError / PrivateTransportError carry a stable code
        detail = getattr(error, "detail", None)
        return getattr(error, "code", None) or (detail.get("code") if isinstance(detail, dict) else None) or type(error).__name__
    return "returned"


def authorize_read(case, patch):
    from apps.events.contracts.providers import ReadPurpose
    from apps.events.submissions import read_policy
    end = case.bounds[1]
    asset = NS(pk=1, expired_at=None, expires_at=end, state="ready", scan_status="clean", object_key="k", final_version_id="",
               actual_bytes=5, canonical_mime="text/plain", original_filename="f.txt", snapshot_refs=None)
    patch.setattr(read_policy, "model_for", lambda participant: NS(objects=NS(filter=lambda **kw: NS(first=lambda: asset))))
    reader = read_policy.EventAssetReader(policy=NS(require=lambda **kw: ()), bucket="b")
    for expires, expired, wanted in ((end, None, ("ok", "asset_expired", "asset_expired")), (None, None, ("ok",) * 3), (end + 10 * SECOND, end, ("asset_expired",) * 3)):
        asset.expires_at, asset.expired_at = expires, expired
        for at, want in zip((end - EDGE, end, end + EDGE), wanted, strict=True):
            freeze(patch, at)
            got = _code(lambda: reader.authorize_read(actor_id=1, asset_id=1, snapshot_id=None, purpose=ReadPurpose.TEAM_ORIGINAL))
            assert got == ("returned" if want == "ok" else want), (case.name, expires, expired, at, got)


def download(case, patch):
    from apps.events.submissions.downloads import download_response
    end = case.bounds[1]
    asset = NS(size=10, locator=object(), mime="text/plain", filename="f.txt", limits=(end,))
    reader = NS(authorize_read=lambda **kw: asset)
    request = NS(headers={}, method="HEAD")
    rows = ((end - 2 * SECOND, 200), (end - SECOND, 200), (end - SECOND + EDGE, 410), (end, 410), (end + EDGE, 410))
    for at, status in rows:
        freeze(patch, at)
        got = download_response(request=request, reader=reader, storage_reader=None, actor_id=1, asset_id=1, snapshot_id=None, purpose="team_original").status_code
        assert got == status, (case.name, at, got)
    asset.limits = (None,)
    freeze(patch, end)
    assert download_response(request=request, reader=reader, storage_reader=None, actor_id=1, asset_id=1, snapshot_id=None, purpose="x").status_code == 200, case.name


def resume(case, patch):
    from apps.events.submissions import api_assets as module, stage_runtime
    end = case.bounds[1]
    asset = NS(generation=1, version=2, state="uploading", multipart_upload_id="", expires_at=None, last_activity_at=None, upload_not_after=None,
               pk=5, save=lambda **kw: None, declared_bytes=1, part_size=1)
    context = NS(event=NS(makerspace=None), late_policy="reject")

    @contextmanager
    def locked(**kw):
        yield context
    port = NS(locked=locked, receipt=lambda **kw: None, store_receipt=lambda **kw: None)
    patch.setattr(module, "asset_standing", lambda **kw: None)
    patch.setattr(module, "owned_asset", lambda **kw: None)
    patch.setattr(module, "boundary", lambda: port)
    patch.setattr(module, "model_for", lambda participant: NS(objects=NS(select_for_update=lambda: NS(filter=lambda **kw: NS(first=lambda: asset)))))
    patch.setattr(module, "canonical_digest", lambda body: "digest")
    patch.setattr(module, "record", lambda *a, **kw: None)
    patch.setattr(module, "runtime", lambda: NS(storage=NS(initialize=lambda row, now: (("descriptor",), None, None))))
    patch.setattr("apps.makerspaces.storage_events_programme.refresh_obligation_locked", lambda row: None)
    cutoff = {"at": end}
    patch.setattr(stage_runtime, "team_cutoff", lambda ctx: cutoff["at"])

    def refresh(at):
        asset.last_activity_at = asset.upload_not_after = None
        freeze(patch, at)
        return _code(lambda: module.resume_upload(actor=NS(pk=1), event_id=1, team_id=2, asset_id=5, participant=False,
                                                  expected_version=2, generation=1, operation_id="op", refresh=True))
    for at, want in ((end - 2 * SECOND, "returned"), (end - SECOND, "returned"), (end - SECOND + EDGE, "uploads_closed"), (end, "uploads_closed"), (end + EDGE, "uploads_closed")):
        assert refresh(at) == want, (case.name, at)
        if want == "returned":
            assert (asset.last_activity_at, asset.upload_not_after) == (at, end if at >= end - SECOND else at + timedelta(seconds=min(900, int((end - at).total_seconds())))), (case.name, at)
    cutoff["at"] = None  # no cutoff: the 900 s upload cap applies
    assert refresh(end) == "returned" and asset.upload_not_after == end + timedelta(seconds=900), case.name


def pairwise_select(case, patch):
    from apps.events.judging import pairwise_workflow as module
    end = case.bounds[1]
    seen = {}
    assignments = NS(filter=lambda **kw: seen.update(kw) or NS(exclude=lambda **kw2: NS(values_list=lambda *a, **kw3: [])))
    round_ = NS(pk=1, minutes_per_view=7, min_reviews=1, assignments=assignments)
    patch.setattr(module, "live_snapshots", lambda r: {})
    patch.setattr(module, "selection_state", lambda r, snaps: ("state", {}))
    patch.setattr(module, "candidates", lambda r, j, snaps: [])
    patch.setattr(module, "choose", lambda *a, **kw: (None, 3))
    cursor = NS(previous_id=None, previous=None, draw_count=0)
    for at in (end - EDGE, end, end + EDGE):
        seen.clear()
        freeze(patch, at)
        assert module.select(NS(pk=1), round_, NS(role_assignment_id=3, track_ids=()), cursor) is None, case.name
        assert (seen["state"], seen["assigned_at__gte"]) == ("assigned", at - timedelta(minutes=7)), (case.name, at)
    assert cursor.draw_count == 3, case.name


def _eligibility_probe(patch, at_log):
    from apps.events.contributions import ports as contribution_ports
    teams = NS(own_ids=lambda **kw: [11], require_eligible=lambda **kw: at_log.append(kw["at"]), require_practice=lambda **kw: None,
               skills=lambda **kw: [], member_ids=lambda **kw: ())
    return teams, contribution_ports


def mentor_preview(case, patch):
    from apps.events import event_authority
    from apps.events.mentoring import assignment_workflow as module
    from apps.makerspaces import guards
    end, logged = case.bounds[1], []
    teams, _ = _eligibility_probe(patch, logged)
    patch.setattr(event_authority, "require", lambda *a, **kw: None)
    patch.setattr(guards, "require_feature", lambda *a, **kw: None)
    patch.setattr(module, "ports", lambda: NS(teams=teams))
    patch.setattr(module, "EventRoleAssignment", NS(objects=NS(filter=lambda **kw: NS(select_related=lambda *a: NS(order_by=lambda *b: [])))))
    patch.setattr(module, "allocate", lambda **kw: "allocated")
    for at in (end - EDGE, end, end + EDGE):
        del logged[:]
        freeze(patch, at)
        assert module.preview(actor=NS(), event=NS(pk=1, makerspace=NS()), payload={"team_ids": [11], "mode": "manual"}) == "allocated"
        assert logged == [at], (case.name, at)


def office_hours(case, patch):
    from apps.events.mentoring import views_office_hours as module
    end, logged = case.bounds[1], []
    teams, _ = _eligibility_probe(patch, logged)
    patch.setattr(module.OfficeHoursListView, "event", lambda self, request, pk, makerspace_id, standing=None: NS(pk=pk))
    patch.setattr(module, "ports", lambda: NS(teams=teams))
    patch.setattr(module, "paginated", lambda request, rows, project: "page")
    for at in (end - EDGE, end, end + EDGE):
        del logged[:]
        freeze(patch, at)
        assert module.OfficeHoursListView().get(NS(user=NS(pk=4)), 7, 1) == "page", case.name
        assert logged == [at], (case.name, at)


def apply_template(case, patch):
    from apps.events import services_registration_state as state, organization_audience, services_series_templates as module
    end, promoted = case.bounds[1], []
    patch.setattr(state, "promote_automatically", lambda event, actor: promoted.append(event))
    patch.setattr(organization_audience, "candidate_ids", lambda event: [])
    patch.setattr(module, "audit", NS(record=lambda *a, **kw: None))
    series = NS(registration_audience="accounts", organization_admission_blocked=False)
    for at, promotes in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        event = NS(registration_audience="participating_organizations", organization_admission_blocked=True, series_override_fields=[],
                   version=1, status="published", ends_at=end, makerspace=NS(), save=lambda **kw: None)
        del promoted[:]
        freeze(patch, at)
        module._apply_template(series, event, {"registration_audience"})
        assert (event.registration_audience, event.organization_admission_blocked, event.version) == ("accounts", False, 2), (case.name, at)
        assert bool(promoted) is promotes, (case.name, at)
    event.status, event.registration_audience, event.organization_admission_blocked = "cancelled", "participating_organizations", True
    del promoted[:]
    freeze(patch, end - EDGE)
    module._apply_template(series, event, {"registration_audience"})
    assert not promoted, case.name


def _admission_event(end, status="published"):
    return NS(pk=1, status=status, ends_at=end, makerspace=NS())


def transition(case, patch):
    from apps.events import organization_audience, registration_access
    from apps.events.hackathons import admission_transactions
    from apps.events import services_registration_admission as module
    from apps.operations import cancellation_restore
    end, recorded = case.bounds[1], []
    event = _admission_event(end)
    row = NS(event=event, status="pending_approval", pk=9, member=NS(), ticket_type=NS(), version=1, save=lambda **kw: None)
    app = NS(date_review_required=False)
    patch.setattr(module, "_application", lambda *a, **kw: (app, row))
    patch.setattr(organization_audience, "require_queued_admission", lambda *a: None)
    patch.setattr(admission_transactions, "require_member", lambda member: None)
    patch.setattr(registration_access, "require_registration_access", lambda *a: None)

    def room(*a, **kw):
        raise Reached
    patch.setattr(module, "registration_spots_left", room)

    def cancel(record, now):
        recorded.append(now)
        raise Reached
    patch.setattr(cancellation_restore, "record_cancellation", cancel)
    for at, want in ((end - EDGE, "ok"), (end, "invalid_transition"), (end + EDGE, "invalid_transition")):
        freeze(patch, at)
        row.status = "pending_approval"
        assert _code(lambda: module.transition_locked(application_id=1, registration_id=9, transition="confirm", actor=NS(), reason_code="x", locks=NS())) == want, (case.name, at)
    for at in (end - EDGE, end, end + EDGE):  # a cancel is never time-gated, it stamps the clock
        freeze(patch, at)
        row.status = "registered"
        del recorded[:]
        assert _code(lambda: module.transition_locked(application_id=1, registration_id=9, transition="cancel", actor=NS(), reason_code="x", locks=NS())) == "ok"
        assert recorded == [at], (case.name, at)
    event.status, row.status = "cancelled", "pending_approval"
    freeze(patch, end - EDGE)
    assert _code(lambda: module.transition_locked(application_id=1, registration_id=9, transition="confirm", actor=NS(), reason_code="x", locks=NS())) == "invalid_transition"


def contributor(case, patch):
    from apps.accounts.models import User
    from apps.events import event_authority, registration_access, ticketing
    from apps.events import services_registration_admission as module
    from apps.events.contributions import role_policy
    from apps.events.models import Event
    end = case.bounds[1]
    event = _admission_event(end)
    patch.setattr(module, "assert_lock_context", lambda locks: None)
    patch.setattr(module, "get_object_or_404", lambda *a, **kw: NS(pk=5))
    patch.setattr(Event, "objects", NS(get=lambda pk: event))
    patch.setattr(User, "objects", NS(get=lambda pk: NS(pk=pk)))
    patch.setattr(event_authority, "require", lambda *a, **kw: None)
    patch.setattr(registration_access, "require_registration_access", lambda *a: None)
    patch.setattr(role_policy, "require_requirements", lambda **kw: None)

    def ticket(*a, **kw):
        raise Reached
    patch.setattr(ticketing, "select_ticket", ticket)
    request = NS(event_id=1, member_id=2, assignment_id=5, capacity_policy="event_capacity", ticket_type_id=None)
    locks = NS(event_id=1, account_ids=(2, 3))
    for at, want in ((end - EDGE, "ok"), (end, "invalid_transition"), (end + EDGE, "invalid_transition")):
        freeze(patch, at)
        assert _code(lambda: module.admit_contributor_locked(request=request, actor_id=3, operation_id="op", locks=locks)) == want, (case.name, at)
    event.status = "cancelled"
    freeze(patch, end - EDGE)
    assert _code(lambda: module.admit_contributor_locked(request=request, actor_id=3, operation_id="op", locks=locks)) == "invalid_transition"


_E = "events."
CASES = {
    key(_E + "submissions.read_policy", "EventAssetReader.authorize_read"): authorize_read,
    key(_E + "submissions.downloads", "download_response"): download,
    key(_E + "submissions.api_assets", "resume_upload"): resume,
    key(_E + "judging.pairwise_workflow", "select"): pairwise_select,
    key(_E + "mentoring.assignment_workflow", "preview"): mentor_preview,
    key(_E + "mentoring.views_office_hours", "OfficeHoursListView.get"): office_hours,
    key(_E + "services_series_templates", "_apply_template"): apply_template,
    key(_E + "services_registration_admission", "transition_locked"): transition,
    key(_E + "services_registration_admission", "admit_contributor_locked"): contributor,
}
