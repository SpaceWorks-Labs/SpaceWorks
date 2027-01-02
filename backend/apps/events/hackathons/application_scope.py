"""Unit-limited staff see and act on their own unit's applications only (decisions 2204, 2219).

An assigned reviewer with no unit limit is untouched. An out-of-unit application answers like a
missing one, and a batch holding one is refused whole.
"""
from django.db.models import Q
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.events import unit_scope

from .admission_models import HackathonApplication


def narrow_applications(queryset, actor, makerspace_id):
    return unit_scope.narrow(queryset, actor, makerspace_id, "member_id")


def require_applications(actor, event, *, application_ids=(), cohort_ids=()):
    allowed = unit_scope.allowed_ids(actor, event.makerspace_id)
    if allowed is None:
        return
    chosen = HackathonApplication.objects.filter(event=event).filter(
        Q(pk__in=list(application_ids)) | Q(cohort_id__in=list(cohort_ids)))
    if chosen.exclude(member_id__in=allowed).exists():
        raise NotFound(gettext("Not found."))


def require_subjects(actor, event, rows):
    """`rows` are request or batch entries naming an application or a cohort; bad ids are refused later."""
    def ids(key):
        return [value for row in rows if type(value := row.get(key)) is int]

    require_applications(actor, event, application_ids=ids("application_id"), cohort_ids=ids("cohort_id"))
