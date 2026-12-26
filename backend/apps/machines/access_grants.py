"""THE decision on whether a member may use a machine (decision 319).

Machine use is granted by the Space Manager (or a Machine Manager inside their machine scope).
Machines may also require a recorded quiz pass. Every caller asks this module and
nothing else: machine sessions (`sessions_rules`), job requests (`service_workflow_*`), machine
bookings (`bookings.services_bookings`), event machine links, guest machine modes and the adapter's
`access.authorize` (through `sessions_rules.refusal`).

* ``can_use(member, machine)`` -> ``(allowed, reason)``; reasons are listed in REASON_TEXT.
* ``can_use_type(member, makerspace, machine_type)`` is the same question for callers that hold only a
  machine TYPE (a job request, a bookable space linked to a type).
* ``require_access`` / ``require_type_access`` raise ``MachineAccessRefused`` (403, code = reason).

A machine "open to all members" needs no grant. Supervision is a separate machine setting and is not
decided here. Fails closed: no member, or an unreadable grant, is a refusal.
"""
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext, gettext_noop
from rest_framework.exceptions import PermissionDenied

NO_ACCESS = "no_machine_access"
EXPIRED = "machine_access_expired"
QUIZ_REQUIRED = "machine_quiz_required"
REASON_TEXT = {
    NO_ACCESS: gettext_noop("You have not been given access to this machine. Ask the machine's manager."),
    EXPIRED: gettext_noop("Your access to this machine has expired. Ask the machine's manager to renew it."),
    QUIZ_REQUIRED: gettext_noop("Pass the required test in your membership dashboard before using this machine."),
}


class MachineAccessRefused(PermissionDenied):
    default_code = NO_ACCESS

    def __init__(self, reason):
        super().__init__({"detail": gettext(REASON_TEXT[reason]), "code": reason}, reason)
        self.code = reason


# Whether a machine lets any member in, or somebody has to be given access (or pass a test) first. The public
# pages show this answer and nothing about who has access. Row and queryset form of one rule.
ACCESS_NEEDED = Q(open_to_all_members=False) | Q(required_quiz__isnull=False)


def access_needed(machine):
    return not machine.open_to_all_members or machine.required_quiz_id is not None


def _grants(member, makerspace_id):
    from .models import MachineAccessGrant
    return MachineAccessGrant.objects.filter(makerspace_id=makerspace_id, member=member, revoked_at__isnull=True)


def _verdict(grants, now):
    rows = list(grants)
    if any(row.expires_at is None or row.expires_at > now for row in rows):
        return True, None
    return False, (EXPIRED if rows else NO_ACCESS)


def passing_quiz_ids(member, makerspace):
    from apps.forms_quiz.models import QuizAttempt
    from apps.makerspaces.membership_features import membership_feature_on

    rows = QuizAttempt.objects.none()
    if membership_feature_on(makerspace, "quizzes"):
        rows = QuizAttempt.objects.filter(
            makerspace=makerspace, quiz__makerspace=makerspace, quiz__archived_at__isnull=True,
            membership__makerspace=makerspace, membership__user=member, membership__status="active",
            status=QuizAttempt.Status.PASSED,
        )
    return rows.order_by().values("quiz_id")


def quiz_requirement_met(member, machine):
    return not machine.required_quiz_id or (
        member is not None and passing_quiz_ids(member, machine.makerspace).filter(
            quiz_id=machine.required_quiz_id,
        ).exists()
    )


def quiz_offer(member, machine):
    """What a `machine_quiz_required` refusal adds: the test this person can take now, or that there is none."""
    from apps.makerspaces.membership_features import membership_feature_on

    from .access import is_active_member
    quiz = machine.required_quiz
    if (quiz is not None and not quiz.archived_at and membership_feature_on(machine.makerspace, "quizzes")
            and is_active_member(member, machine.makerspace_id)):
        return {"quiz_id": quiz.pk, "quiz_title": quiz.title}
    return {"quiz_id": None, "quiz_title": None, "detail": gettext(
        "This machine needs a test that cannot be taken right now. Ask the machine's manager.")}


def require_quiz_pass(member, machine):
    if not quiz_requirement_met(member, machine):
        raise MachineAccessRefused(QUIZ_REQUIRED)


def can_use(member, machine, *, now=None, include_open=True):
    """``(allowed, reason)`` for `member` on `machine`. `include_open=False` ignores "open to all members"
    (a guest-pass holder is not a member, so an open machine does not admit them)."""
    if member is None or not getattr(member, "pk", None) or machine is None:
        return False, NO_ACCESS
    if not (include_open and machine.open_to_all_members):
        scope = Q(machine_id=machine.pk) | Q(machine_type_id=machine.machine_type_id, machine__isnull=True)
        allowed, reason = _verdict(_grants(member, machine.makerspace_id).filter(scope), now or timezone.now())
        if not allowed:
            return False, reason
    if not quiz_requirement_met(member, machine):
        return False, QUIZ_REQUIRED
    return True, None


def can_use_type(member, makerspace, machine_type, *, now=None, include_open=True):
    """The same question for a machine TYPE: any open machine of the type, a type grant, or a grant on any
    machine of the type. A type with no active machine has nothing to gate, so it admits (the request cannot
    be served until a machine exists)."""
    from .models import Machine
    if member is None or not getattr(member, "pk", None) or makerspace is None or machine_type is None:
        return False, NO_ACCESS
    machines = Machine.objects.filter(makerspace=makerspace, machine_type=machine_type, is_active=True)
    if include_open and not machines.exists():
        return True, None
    moment = now or timezone.now()
    type_scope = Q(machine_type_id=machine_type.pk, machine__isnull=True)
    grants = _grants(member, makerspace.pk).filter(type_scope | Q(machine_id__in=machines.values("pk")))
    live = grants.filter(Q(expires_at__isnull=True) | Q(expires_at__gt=moment))
    reachable = machines if live.filter(type_scope).exists() else machines.filter(
        Q(access_grants__in=live) | (Q(open_to_all_members=True) if include_open else Q(pk__in=[])),
    )
    if reachable.filter(required_quiz__isnull=True).exists():
        return True, None
    if reachable.exists():
        if reachable.filter(required_quiz_id__in=passing_quiz_ids(member, makerspace)).exists():
            return True, None
        return False, QUIZ_REQUIRED
    # Keep the legacy type grant when there is no active target, including explicit guest grants.
    return _verdict(grants, moment)


def require_access(member, machine, *, now=None):
    allowed, reason = can_use(member, machine, now=now)
    if not allowed:
        raise MachineAccessRefused(reason)


def require_type_access(member, makerspace, machine_type, *, now=None):
    allowed, reason = can_use_type(member, makerspace, machine_type, now=now)
    if not allowed:
        raise MachineAccessRefused(reason)


def live_grants_for(member, makerspace_id, now=None):
    """The member's live, unexpired grants (for "My machine access")."""
    moment = now or timezone.now()
    return _grants(member, makerspace_id).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=moment))
