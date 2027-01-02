"""#180 S14: the "pushes after the stage deadline" signal, informational only (decision #8).

The existing GitHub check already runs for every stage snapshot (each is its own snapshot). Once a
snapshot's stage has closed, one more look asks GitHub for a commit after that stage's deadline plus
grace; a hit becomes an integrity flag (``github_push_after_stage_deadline``). It never changes
eligibility, triage or state, exactly like the early-commit flag.
"""
import logging
import re
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Case, DateTimeField, DurationField, ExpressionWrapper, F, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

logger = logging.getLogger(__name__)
RULE = "github_push_after_stage_deadline"


def github_since_url(repo_url, since):
    from urllib.parse import urlencode
    from .integrity import github_request_url
    base = github_request_url(repo_url, since).split("?", 1)[0]
    return base + "?" + urlencode({"per_page": 1, "since": since.isoformat()})


def check_after(*, repo_url, deadline, http):
    from .errors import SubmissionError
    try:
        response = http.get_json(github_since_url(repo_url, deadline), allowed_host="api.github.com",
                                 timeout_seconds=3, max_bytes=65536, allow_redirects=False)
    except Exception as exc:
        raise SubmissionError("integrity_provider_unavailable", 503) from exc
    if not isinstance(response, list) or len(response) > 1:
        raise SubmissionError("integrity_provider_unavailable", 503)
    if not response:
        return None
    sha = response[0].get("sha") if isinstance(response[0], dict) else None
    if not isinstance(sha, str) or re.fullmatch(r"[0-9a-f]{40}", sha) is None:
        raise SubmissionError("integrity_provider_unavailable", 503)
    return {"rule_key": RULE, "commit_sha": sha}


def due_checks(space, now, limit=20, *, after=0):
    """Finished first checks whose stage has closed and whose push signal is not yet read.

    Checks past ``after`` come first, then it wraps: a provider outage on the oldest rows must not
    starve the newer ones (B04-F10).
    """
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    grace = ExpressionWrapper(F("snapshot__stage_ref__stage__grace_minutes") * timedelta(minutes=1),
                              output_field=DurationField())
    cutoff = ExpressionWrapper(Coalesce("snapshot__stage_ref__stage__deadline", "event__ends_at") + grace,
                               output_field=DateTimeField())
    rows = (SubmissionIntegrityCheck.objects.filter(makerspace=space, after_deadline_state="",
                                                    state__in=("clear", "flagged", "no_repository"),
                                                    snapshot__stage_ref__isnull=False)
            .annotate(stage_cutoff=cutoff).filter(stage_cutoff__lt=now)
            .select_related("snapshot")
            .order_by(Case(When(pk__gt=after, then=Value(0)), default=Value(1)), "pk")[:min(max(limit, 0), 200)])
    return [(row, row.stage_cutoff) for row in rows]


def sweep_after_deadline(space, now=None):
    """Network first, then one short write per check; a provider outage leaves it for the next sweep."""
    from apps.events.models_r2_l2 import SubmissionIntegrityCheck
    from apps.events.services_write_boundary import write_boundary
    from .errors import SubmissionError
    from .integrity import record_flag_locked
    from .integrity_http import GitHubHttp
    from .pii import prepare_documents
    from .integrity_jobs import integrity_event
    from apps.makerspaces.guards import SurfaceOff
    now = now or timezone.now()
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.get(pk=space.pk)
    from apps.makerspaces.guards import require_feature, require_module
    require_module(space, "events")
    require_feature(space, "events.hackathons")
    require_feature(space, "events.submission_integrity")
    done = 0
    cursor = f"events:stage-push-signal:{space.pk}"
    for check, deadline in due_checks(space, now, after=cache.get(cursor) or 0):
        cache.set(cursor, check.pk, timeout=7 * 24 * 3600)
        try:
            event = integrity_event(check.event_id)
        except SurfaceOff:
            return done
        links = list(check.snapshot.link_refs.filter(kind="repo", provider="github").order_by("pk")[:3])
        state, evidence = ("no_repository", None) if not links else ("clear", None)
        try:
            for link in links:
                try:
                    integrity_event(check.event_id)
                except SurfaceOff:
                    return done
                evidence = check_after(repo_url=link.url, deadline=deadline, http=GitHubHttp())
                if evidence:
                    state = "flagged"
                    break
        except SubmissionError:
            logger.warning("submission_push_signal_unavailable", extra={"check_id": check.pk})
            state = "unavailable"
        try:
            event = integrity_event(check.event_id)
        except SurfaceOff:
            return done
        if state == "unavailable":
            continue
        from apps.events.services_capabilities import admit_capabilities
        admit_capabilities(event, "submissions.stage_integrity.sweep_after_deadline", revalidate=lambda fresh: integrity_event(fresh.pk))
        with prepare_documents(check.event_id), write_boundary(event, lock_only_tenants=(),
            pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
            command="submissions.stage_integrity.sweep_after_deadline"):
            event = integrity_event(check.event_id)
            row = SubmissionIntegrityCheck.objects.select_for_update().get(pk=check.pk)
            if row.after_deadline_state:
                continue
            row.after_deadline_state = state
            row.save(update_fields=["after_deadline_state"])
            if evidence:
                record_flag_locked(actor=None, event=event, snapshot=check.snapshot, evidence=evidence)
        done += 1
    return done
