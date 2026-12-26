"""A rejoining applicant may pay their new application only while it is approved and open."""

from django.db.models import F
from django.utils import timezone

from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipRequest
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import servable_queryset
from apps.payments.models import Payment


def admission_payment_queryset(user, makerspace_id):
    if not (
        user and user.is_authenticated and user.pk and user.is_active
        and user.access_status == user.AccessStatus.ACTIVE
        and getattr(user, "_claim_audit_context", None) is None
    ):
        return Payment.objects.none()
    makerspace = servable_queryset(Makerspace.objects.filter(pk=makerspace_id)).first()
    if makerspace is None or not module_enabled(makerspace, "membership"):
        return Payment.objects.none()
    requests = MembershipRequest.objects.filter(
        makerspace_id=makerspace_id, user=user, admission_managed=True,
        state="awaiting_payment", approved_at__isnull=False, expires_at__gt=timezone.now(),
        admission_payment__makerspace_id=makerspace_id,
        admission_payment__member=user, admission_payment__subject_id=F("pk"),
        admission_payment__subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
        admission_payment__status=Payment.Status.PENDING,
    )
    return Payment.objects.filter(
        pk__in=requests.values("admission_payment_id"), member=user,
        makerspace_id=makerspace_id, subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST,
        status=Payment.Status.PENDING,
    )


def without_closed_applications(queryset, user, makerspace_id):
    """A former member's charges without the unpaid ones of applications nobody can pay any more.

    Old charges stay (decision 2382). An unpaid application is not an old debt: paying one that
    expired or was never approved would take money for a membership that cannot start."""
    former = MakerspaceMembership.objects.filter(user=user).exclude(status="active")
    closed = Payment.objects.filter(
        makerspace_id__in=former.values("makerspace_id"), status=Payment.Status.PENDING,
        subject_type=Payment.SubjectType.MEMBERSHIP_REQUEST)
    # Archived discovery passes an outer reference; a closed space takes no applications at all.
    if isinstance(makerspace_id, (int, str)):
        if not former.filter(makerspace_id=makerspace_id).exists():
            return queryset
        closed = closed.exclude(pk__in=admission_payment_queryset(user, makerspace_id).values("pk"))
    return queryset.exclude(pk__in=closed.values("pk"))
