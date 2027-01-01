"""Lot B of the D04 missing register, shard 01: admin imports, guardian consent, roster filters and dashboards."""
from contextlib import nullcontext
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)

DAY = timedelta(days=1)


def imported_terms(invoke, case, patch):
    from apps.admin_api import bulk_import_members_terms as module
    zone = ZoneInfo("America/New_York")
    patch.setattr(module, "to_local", lambda space, at: at.astimezone(zone))
    patch.setattr(module, "_values", lambda item, *a: ("plan", case.date, None))
    patch.setattr(module, "term_end", lambda plan, start: None)
    freeze(case, patch)
    for step, ended in zip(STEPS, (True, True, False)):
        patch.setattr(module, "import_term", lambda *a: (case.now - 30 * DAY, case.now + step))
        for given in (None, case.now):
            (item,) = invoke("space", [{"action": "add", "row": 2}], [{}], {}, set(), now=given)
            assert item["term"]["ended"] is ended, (case.name, step)
            last = (case.now + step - timedelta(seconds=1)).astimezone(zone).date().isoformat()
            assert item["term"]["ends_on"] == last
    patch.setattr(module, "import_term", lambda *a: (case.now, module.LIFETIME_ENDS_AT))
    assert invoke("space", [{"action": "add", "row": 2}], [{}], {}, set())[0]["term"]["ends_on"] is None


def spreadsheet_cells(invoke, case, patch):
    midnight = datetime.combine(case.date, time.min)
    assert invoke(midnight) == case.day, case.name
    for step in (-EDGE, EDGE):
        assert invoke(midnight + step) == (midnight + step).isoformat(), (case.name, step)
    assert invoke(case.date) == case.day


def lapsing_consents(invoke, case, patch):
    from apps.admin_api import guardian_terms_preview as module
    freeze(case, patch)
    table(patch, module.GuardianConsentTerms, row(1, makerspace="own", version="v1", is_active=True))
    table(patch, module.MinorProfile, *[row(i, makerspace="own", cleared_at__isnull=True, cleared_at=None,
                                            guardian_user__isnull=False, guardian_user=i, guardian_user_id=i)
                                        for i in range(4)])
    consent = lambda pk, until, space="own": row(pk, makerspace=space, terms=module.GuardianConsentTerms.objects.rows[0],
                                                 revoked_at=None, valid_until=until, profile_id=pk)
    table(patch, module.GuardianConsent, *[consent(i, case.now + step) for i, step in enumerate(STEPS)],
          consent(3, case.now + DAY, "other"))
    for given in (None, case.now):
        assert invoke("own", version="v2", now=given)["consents_lapsing"] == 1, case.name


def joined_days(invoke, case, patch):
    start, end = case.bounds
    members = lambda: Rows(*[row(i, created_at=at) for i, at in enumerate(
        (start - EDGE, start, end - EDGE, end))])
    space = case.space()
    assert [r.pk for r in invoke(members(), {"joined_after": case.day}, space)] == [1, 2, 3], case.name
    assert [r.pk for r in invoke(members(), {"joined_before": case.day}, space)] == [0, 1, 2], case.name
    assert [r.pk for r in invoke(members(), {"joined_after": case.day, "joined_before": case.day}, space)] == [1, 2]


def _consent(until, revoked=None):
    return NS(pk=1, terms_version="v", method="paper", signed_at=None, valid_until=until, revoked_at=revoked,
              signed_name="S", guardian_user_id=None, recorded_by_id=None, revoked_by_id=None)


def consent_live(invoke, case, patch):
    for step, live in zip(STEPS, (False, False, True)):
        assert invoke(_consent(case.now + step), case.now)["is_live"] is live, (case.name, step)
    assert invoke(_consent(case.now + DAY, revoked=case.now), case.now)["is_live"] is False


def consent_list(invoke, case, patch):
    from apps.admin_api import minor_consent_rows as module
    freeze(case, patch)
    patch.setattr(module, "namer", lambda *a: None)
    profile = NS(consents=Rows(*[_consent(case.now + step) for step in STEPS]))
    assert [r["is_live"] for r in invoke(profile, "actor", 1)] == [False, False, True], case.name


def template_budget(invoke, case, patch):
    from apps.admin_api import serializers_email_templates as module
    checked = []
    patch.setattr(module, "cache", NS(get=nothing, set=nothing))
    patch.setattr(module, "validate_email_template_strings", lambda *a: checked.append(1))
    template = NS(stream="s", audience="a", key="k", subject="s", text_body="t", html_body="h")
    deadline = 1000.0
    for clock, expected in ((deadline - 1e-6, ""), (deadline, None), (deadline + 1e-6, None)):
        patch.setattr(module, "time", NS(monotonic=lambda: clock))
        assert invoke(template, deadline=deadline) == expected, (case.name, clock)
    assert len(checked) == 1


def payload_retention(invoke, case, patch):
    from apps.admin_api import tasks as module
    from apps.operations.cloud_jobs import rotation
    from apps.tenant_migration import gate_runtime
    freeze(case, patch)
    cutoff = case.now - module.IMPORT_PAYLOAD_RETENTION
    job = lambda pk, at, space=1, **more: row(pk, completed_at=at, status=module.BulkImportJob.Status.COMPLETED,
                                              result={}, upload="f", rows=[], mapping={}, error="", makerspace_id=space,
                                              **more)
    table(patch, module.BulkImportJob, *[job(i, cutoff + step) for i, step in enumerate(STEPS)])
    taken = []
    patch.setattr(rotation, "take", lambda rows, name, limit, **_more: taken.extend(r.pk for r in rows) or [])
    patch.setattr(gate_runtime, "fanout_tenant_write", lambda *a, **k: nullcontext(True))
    # ``run`` is the task's own body; calling the task would first ask the database for the deployment gate.
    assert module.purge_expired_import_payloads.run() == {"purged": 0, "skipped": 0}
    assert taken == [0, 1], (case.name, taken)


def download_ready(invoke, case, patch):
    from apps.admin_api import views_member_privacy_requests as module
    from apps.data_export.models import DataExportJob
    freeze(case, patch)
    table(patch, module.MembershipErasureRequest)
    patch.setattr(module, "feature_enabled", lambda *a: True)
    patch.setattr(module, "person_link", lambda space, job: "link")
    patch.setattr(module, "prepared_reason", nothing)
    user = NS(is_walk_in=False)
    for step, ready in zip(STEPS, (False, False, True)):
        job = row(1, prepared_by_staff=True, status=DataExportJob.Status.AVAILABLE, expires_at=case.now + step)
        patch.setattr(module, "subject_jobs", lambda *a: Rows(job))
        got = invoke("actor", NS(pk=1), user)
        assert got["person_link"] == ("link" if ready else "") and got["latest"] is job, (case.name, step)


def attention_instant(case, patch):
    """``read_attention`` is a closure of the dashboard callback, which is therefore the command that is run."""
    from config import control_dashboard as module
    freeze(case, patch)
    for name in ("space_totals", "overview_totals", "quick_links", "backup_status", "limits_near", "group_map",
                 "internal_records", "console_links"):
        patch.setattr(module, name, lambda *a: [])
    seen = []
    patch.setattr(module, "attention_items", lambda now: seen.append(now) or ["item"])
    assert module.dashboard_callback(None, {})["control_attention"] == ["item"]
    assert seen == [case.now], (case.name, seen)


CASES = dict((
    case_of("admin_api.bulk_import_members_terms", "add_terms", imported_terms),
    case_of("admin_api.bulk_import_parsers", "_typed", spreadsheet_cells),
    case_of("admin_api.guardian_terms_preview", "publish_preview", lapsing_consents),
    case_of("admin_api.member_roster_filters", "_more_roster_filters", joined_days),
    case_of("admin_api.minor_consent_rows", "_consent_row", consent_live),
    case_of("admin_api.minor_consent_rows", "consent_rows", consent_list),
    case_of("admin_api.serializers_email_templates", "template_problem", template_budget),
    case_of("admin_api.tasks", "purge_expired_import_payloads", payload_retention),
    case_of("admin_api.views_member_privacy_requests", "_state", download_ready),
    ("config/control_dashboard.py::dashboard_callback.read_attention", attention_instant),
))
