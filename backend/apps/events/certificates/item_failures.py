"""Why one certificate of a batch could not be made, in words staff can act on."""
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as ModelValidationError
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.events.contributions.errors import SubjectRefused
from apps.events.credentials.errors import ProgrammeConflict
from apps.events.exceptions import EventInvalidTransition
from apps.hardware_requests.lending_privacy import LendingRulesNotMet

# Refusals that answer the same way on every retry. Anything else (a database or key outage) is left
# to abort the chunk so it is tried again. A cancelled event fails the item, not the worker.
PERMANENT = (ProgrammeConflict, NotFound, EventInvalidTransition, PermissionDenied, ValidationError,
             ModelValidationError, DjangoPermissionDenied, Http404, LendingRulesNotMet, SubjectRefused)


def code_for(error):
    if isinstance(error, ValidationError):
        detail = error.detail if isinstance(error.detail, dict) else {}
        return "layout_does_not_fit" if "layout" in detail else "certificate_invalid"
    if isinstance(error, ModelValidationError):
        return "certificate_invalid"
    return "certificate_ineligible"


def reason_for(code):
    if code == "layout_does_not_fit":
        return gettext("Their details do not fit the certificate design. Enlarge the text box, then issue again.")
    if code == "certificate_invalid":
        return gettext("The certificate could not be made. Check the recipient's name and the design, then issue again.")
    return gettext("This person is no longer eligible for this certificate.")


PAGE = 100


def describe(batch, *, viewer=None, page=1):
    """One page of failed items with the person's name.

    A unit-limited viewer sees only their own unit's names, and a superadmin without an open
    personal-data window sees every name masked.
    """
    from apps.accounts.pii_presentation import mask_data, pii_visible
    from apps.accounts.platform_authority import is_platform_superadmin
    from apps.events import unit_scope
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.models_registration import EventRegistration

    rows = list(batch.items.filter(state="failed").order_by("pk")[(page - 1) * PAGE:page * PAGE])
    if not rows:
        return []
    ids = {kind: [row.subject_id for row in rows if row.subject_kind == kind]
           for kind in ("registration", "role_assignment")}
    people = {("registration", row.pk): (row.member_id, row.name) for row in
              EventRegistration.objects.filter(event_id=batch.event_id, pk__in=ids["registration"])}
    people.update({("role_assignment", row.pk): (row.member_id, row.member.display_name or row.member.username)
                   for row in EventRoleAssignment.objects.filter(
                       event_id=batch.event_id, pk__in=ids["role_assignment"]).select_related("member")})
    allowed = None if viewer is None else unit_scope.allowed_ids(viewer, batch.event.makerspace_id)
    masked = is_platform_superadmin(viewer) and not pii_visible(viewer, batch.event.makerspace_id)
    result = []
    for row in rows:
        member_id, name = people.get((row.subject_kind, row.subject_id), (None, ""))
        if allowed is not None and member_id not in allowed:
            name = ""
        item = {"id": row.pk, "error_code": row.error_code, "reason": reason_for(row.error_code),
                "subject_kind": row.subject_kind, "subject_id": row.subject_id, "name": name or ""}
        if masked and mask_data(item, ("name",)):
            item["pii_masked"] = True
        result.append(item)
    return result
