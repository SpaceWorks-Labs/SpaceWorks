"""Server-side narrowing and tab counts for the staff machine-service job list (paged-lists-r1 F1).

The list is paged (24 a page, decision 2096), so a screen that searched, filtered or counted on the
client saw one page only. Every narrowing here runs on the queryset `_read_or_collect_queryset` has
already scoped (tenant, machine role scope, decision 963 requester units) and before paging, so a
filter can only narrow what the actor may read, never widen it.
"""

from django.conf import settings
from django.db.models import Count, Q, Value
from django.db.models.functions import Concat
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.accounts.pii_presentation import pii_visible
from apps.admin_api.views_machine_service_common import _query_int
from apps.hardware_requests.workflow_errors import RequestValidationError
from apps.machines.models import MachineServiceRequest
from apps.payments.models import Payment

MAX_SEARCH_LENGTH = 200
NO_MACHINE = "none"

JOB_LIST_FILTERS = [
    OpenApiParameter("q", str, OpenApiParameter.QUERY,
                     description="Search the title, requester name or username, or `#<job number>`. "
                                 "With encryption on, a requester name needs at least three characters."),
    OpenApiParameter("requester", int, OpenApiParameter.QUERY, description="Only this requester's jobs (account id)."),
    OpenApiParameter("job_machine", str, OpenApiParameter.QUERY,
                     description="The machine a job is on: its assigned machine, else its bucket's machine. "
                                 "`none` = no machine yet."),
    OpenApiParameter("counts", bool, OpenApiParameter.QUERY,
                     description="Add `counts`: jobs per status under every filter except `status`, their total, "
                                 "and `unpaid` (jobs whose charge is still pending) under every filter."),
]

JOB_COUNTS_FIELD = serializers.DictField(required=False, help_text=(
    "Only with `counts=true`: `{statuses: {<status>: n}, total: n, unpaid: n}`."))

SEARCH_INCOMPLETE_FIELD = serializers.BooleanField(help_text=(
    "True when too many jobs matched the requester name to check them all, so some name matches may be missing."))


def narrow_jobs(request, rows, *, by_status=True, makerspace_id=None):
    """Apply the list's query filters to the already-scoped ``rows`` of makerspace ``makerspace_id``."""
    params = request.query_params
    status_value = params.get("status")
    wanted = None
    if by_status and status_value not in (None, ""):
        # One status, or several separated by commas (a status tab group such as "active"). An unknown
        # part (a typo, a trailing comma, a stale saved view) is refused rather than read as "no jobs".
        wanted = status_value.split(",")
        if any(part not in MachineServiceRequest.Status.values for part in wanted):
            raise RequestValidationError(gettext("Choose a known job status."), code="invalid_status_filter")
    for name, field in (
        ("machine", "bucket__machine_id"),
        ("bucket", "bucket_id"),
        ("queue", "queue_id"),
        ("requester", "requester_id"),
    ):
        if value := _query_int(request, name):
            rows = rows.filter(**{field: value})
    # The id is preferred: slugs are unique only within the global/tenant split.
    if machine_type_id := _query_int(request, "machine_type_id"):
        rows = rows.filter(
            Q(queue__machine_type_id=machine_type_id)
            | Q(bucket__machine__machine_type_id=machine_type_id)
            | Q(assigned_machine__machine_type_id=machine_type_id)
        )
    elif machine_type := params.get("machine_type"):
        rows = rows.filter(
            Q(queue__machine_type__slug=machine_type)
            | Q(bucket__machine__machine_type__slug=machine_type)
            | Q(assigned_machine__machine_type__slug=machine_type)
        )
    if params.get("job_machine") == NO_MACHINE:
        rows = rows.filter(assigned_machine__isnull=True, bucket__isnull=True)
    elif machine_id := _query_int(request, "job_machine"):
        rows = rows.filter(Q(assigned_machine_id=machine_id) | Q(assigned_machine__isnull=True, bucket__machine_id=machine_id))
    # paged-lists-r3 F2: status is plain SQL applied after the search, so the requester-name match always sees
    # the same status-free rows in the list and both counts of one request, and is computed once.
    rows = _search(rows, (params.get("q") or "").strip(), makerspace_id, request)
    return rows if wanted is None else rows.filter(status__in=wanted)


def _search(rows, term, makerspace_id=None, request=None):
    if len(term) > MAX_SEARCH_LENGTH:
        raise ValidationError({"q": gettext("Search is too long.")})
    if not term:
        return rows
    match = Q(title__icontains=term) | Q(requester__username__icontains=term)
    # Names are hidden from a superadmin without an open window, so a search must not confirm them either.
    if request is None or pii_visible(request.user, makerspace_id):
        rows = rows.annotate(
            requester_full_name_search=Concat("requester__first_name", Value(" "), "requester__last_name"))
        match |= (_requester_name_match(rows, term, makerspace_id, request)
                  | Q(requester_full_name_search__icontains=term))
    number = term.removeprefix("#")
    if number.isdigit() and len(number) <= 18:
        match |= Q(pk=int(number))
    return rows.filter(match)


def _requester_name_match(rows, term, makerspace_id, request=None):
    """`requester_name` is mapped scoped PII (paged-lists-r2 F1): with encryption on its column holds a
    `pii:gcm:v1:` envelope, so SQL never searches it. Candidates come from the blind index and are kept only
    once the decrypted value matches, over the already-scoped ``rows`` (hardware_requests/queue_views.py)."""
    if not settings.PII_ENCRYPTION_ENABLED:
        return Q(requester_name__icontains=term)
    memo = getattr(request, "_job_name_matches", None) if request is not None else None
    if memo is not None and (makerspace_id, term) in memo:  # paged-lists-r3 F2: once per request
        return Q(pk__in=memo[(makerspace_id, term)])
    from apps.encryption.blind_index import normalized_name
    from apps.encryption.search import indexed_candidates, legacy_plaintext_candidates, verified_ids

    candidates = []
    if len(normalized_name(term)) >= 3:  # paged-lists-r3 F1: a shorter name term is no cap hit
        try:
            # Only jobs already inside the reader's scope and filters count toward the candidate cap.
            candidates = indexed_candidates(makerspace_id=makerspace_id, model_label="machines.MachineServiceRequest",
                                            field_name="requester_name", term=term, base_ids=rows.values("pk"))
        except ValidationError:  # "Refine search.": too many to check, so the page says some may be missing
            if request is not None:
                request._job_name_search_incomplete = True
    ids = set()
    if candidates:
        ids.update(verified_ids(rows.filter(pk__in=candidates), field_name="requester_name", term=term))
    if settings.PII_ENCRYPTION_DUAL_READ:  # pre-backfill rows have no index yet
        ids.update(legacy_plaintext_candidates(rows, field_name="requester_name", term=term))
    if request is not None:
        request._job_name_matches = {**(memo or {}), (makerspace_id, term): ids}
    return Q(pk__in=ids)


def search_incomplete(request):
    """True when the requester-name search hit the candidate cap on this request (paged-lists-r3 F1)."""
    return getattr(request, "_job_name_search_incomplete", False) is True


def wants_counts(request):
    return request.query_params.get("counts") in ("1", "true", "True")


def job_counts(request, makerspace_id, scoped):
    """Per-status counts (every filter but `status`, as the tabs show), the total, and the pending-charge count."""
    tab_rows = MachineServiceRequest.objects.filter(
        pk__in=narrow_jobs(request, scoped, by_status=False, makerspace_id=makerspace_id).values("pk"))
    statuses = dict.fromkeys(MachineServiceRequest.Status.values, 0)
    statuses.update(tab_rows.order_by().values_list("status").annotate(n=Count("pk")))
    unpaid = (
        Payment.objects.filter(
            makerspace_id=makerspace_id,
            subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
            subject_id__in=narrow_jobs(request, scoped, makerspace_id=makerspace_id).values("pk"),
            status=Payment.Status.PENDING,  # paged-lists-r2 F2: a cancelled charge is not owed
        ).values("subject_id").distinct().count()
    )
    return {"statuses": statuses, "total": sum(statuses.values()), "unpaid": unpaid}
