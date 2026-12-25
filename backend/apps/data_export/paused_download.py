"""A paused space stays closed to its members, but a copy of their data still reaches them (decisions 2362 and 2365).

The platform operator prepares the file on the member's page. The person downloads exactly that file, by the link the
operator sends them. Listing, polling and asking for an export stay refused, and so does a file made before the pause.
"""
from django.conf import settings
from django.db.models import F

from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import public_availability_queryset
from apps.space_controls.errors import SpaceSuspended

from .models import DataExportJob

SUSPENDED = Makerspace.LifecycleState.SUSPENDED


def operator_files():
    """Exports made for a person while their space was paused: only the platform operator can write there.

    This one query sees a paused space for other people than the operator. What protects it: a person reaches it only
    through ``refuse_unless_operator_file``, which adds their own account and the one file; the hourly sweep only finishes
    what the operator started; and ``signed_download`` still wants a finished file that has not expired
    (tests/data_export/test_paused_copy.py). An archived space is left out like everywhere else.
    """
    paused = public_availability_queryset(Makerspace.objects.filter(lifecycle_state=SUSPENDED))
    return DataExportJob.objects.filter(
        fidelity="SUBJECT", prepared_by_staff=True, makerspace__in=paused,
        created_at__gte=F("makerspace__control_state__suspended_at"),
    )


def refuse_unless_operator_file(user, space, job_id):
    """In a paused space the person reaches one thing: their own file that the operator prepared."""
    if space.lifecycle_state != SUSPENDED:
        return
    if job_id is None or not operator_files().filter(pk=job_id, makerspace_id=space.pk, requested_by=user).exists():
        raise SpaceSuspended()


def file_path(space_id, job_id):
    """The page that offers this one file. It needs nothing else of the space, so it works while the space is paused."""
    return f"/member/your-data/{space_id}/{job_id}"


def person_link(space, job):
    """What the operator sends the person. Always the platform's own address: a paused space's domain may be closed."""
    if space.lifecycle_state != SUSPENDED or not operator_files().filter(pk=job.pk).exists():
        return ""
    return settings.PUBLIC_APP_BASE_URL.rstrip("/") + file_path(space.pk, job.pk)
