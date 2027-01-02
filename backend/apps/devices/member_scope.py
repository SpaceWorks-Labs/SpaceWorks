"""Decision 2240: device rows that name a person follow that person's unit (`makerspaces/member_unit_scope`).

A machine is shared by the whole area, so a limited manager still runs, watches and configures it. A job, a file
of a job, a card, a PIN or an access record belongs to a person: outside the unit it does not exist for them.
A person is found the way the Machines console finds one, so both surfaces answer alike: a job by its requester,
a session by its member. Rows whose job or session is gone have no unit left and are hidden (fail closed).
"""
from django.db.models import Q

from apps.accounts import rbac
from apps.groupings.models import StaffGroupingScope
from apps.makerspaces.member_unit_scope import is_narrowed, narrow_user_queryset, user_in_scope
from apps.makerspaces.models_member_units import StaffUnitScope

JOBS = rbac.Action.MANAGE_MACHINES


def _limited_spaces(actor):
    """The spaces whose limits confine this actor now: usually none, so no other query runs."""
    own = {"membership__user_id": actor.pk, "membership__status": "active"}
    spaces = {pk for model in (StaffUnitScope, StaffGroupingScope)
              for pk in model.objects.filter(**own).values_list("makerspace_id", flat=True)}
    return [pk for pk in sorted(spaces) if is_narrowed(actor, pk, JOBS)]


def _requests(actor, makerspace_id):
    from apps.machines.models import MachineServiceRequest
    return narrow_user_queryset(MachineServiceRequest.objects.filter(makerspace_id=makerspace_id), actor,
                                makerspace_id, "requester_id", JOBS).values("pk")


def _sessions(actor, makerspace_id):
    from apps.machines.models import MachineSession
    return narrow_user_queryset(MachineSession.objects.filter(makerspace_id=makerspace_id), actor, makerspace_id,
                                "member_id", JOBS).values("pk")


def request_in_scope(actor, request):
    return user_in_scope(actor, request.makerspace_id, request.requester_id, JOBS)


def narrow_jobs(queryset, actor):
    """`PrinterJob` rows of any number of spaces."""
    for makerspace_id in _limited_spaces(actor):
        queryset = queryset.filter(~Q(makerspace_id=makerspace_id)
                                   | Q(service_request_id__in=_requests(actor, makerspace_id)))
    return queryset


def narrow_artifacts(queryset, actor, makerspace_id):
    """Files of one space. A file linked to no job and no session belongs to the machine and stays."""
    if not is_narrowed(actor, makerspace_id, JOBS):
        return queryset
    return queryset.filter(
        Q(service_request_id__isnull=True) | Q(service_request_id__in=_requests(actor, makerspace_id)),
        Q(session_id__isnull=True) | Q(session_id__in=_sessions(actor, makerspace_id)))


def narrow_usage(queryset, actor, makerspace_id):
    """Usage records of one space: a record of a session follows the member who ran it."""
    if not is_narrowed(actor, makerspace_id, JOBS):
        return queryset
    return queryset.filter(Q(session_id_snapshot__isnull=True)
                           | Q(session_id_snapshot__in=_sessions(actor, makerspace_id)))
