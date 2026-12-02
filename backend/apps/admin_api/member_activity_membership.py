"""Decision 977 (interconnect-final): the member 360's `membership` area.

The member page shows a person their membership, plan, pause, card, groupings, certifications, test results,
lost-and-found claims and projects; this is the staff view of the same set, so the two never drift. Counts and flags
for every staff viewer the 360 admits (decision 248); linked rows (a pause, a pending claim, a test awaiting grading)
only for `manage_members`. Each fact is read only while the capability behind it is on in the space, so an
off feature shows nothing and never a misleading zero. The view has already applied `member_unit_scope`.
"""

from django.db.models import Q
from django.utils import timezone

from apps.accounts import rbac
from apps.makerspaces.platform import feature_enabled, module_enabled

ROWS = 5


def _row(obj, label, status, at, **filters):
    return {"id": obj.pk, "label": label, "status": status, "at": at,
            "link": {"tab": "members", "filters": {k: str(v) for k, v in filters.items()}}}


def membership_profile(actor, space, user):
    from apps.groupings.models import MembershipGroupingValue
    from apps.makerspaces.models import (
        AccountProject, LostFoundItem, MakerspaceMembership, MemberCard, MembershipFreeze, MembershipTerm)

    membership = MakerspaceMembership.objects.filter(makerspace=space, user=user).first()
    if membership is None:
        return None
    now = timezone.now()
    can_rows = rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)
    rows, extra = [], {}
    term = MembershipTerm.objects.filter(membership=membership, status="active").select_related("plan").order_by("-ends_at").first()
    extra["plan"] = term.plan.name if term else ""
    extra["card"] = MemberCard.objects.filter(membership=membership, revoked_at__isnull=True).exists()
    extra["groupings"] = MembershipGroupingValue.objects.filter(membership=membership).count()
    extra["projects"] = AccountProject.objects.filter(
        Q(profile__user=user) | Q(teammates__user=user), public_visible=True).distinct().count()
    extra["paused"] = False
    if feature_enabled(space, "membership.freeze"):
        freeze = MembershipFreeze.objects.filter(membership=membership, status="active").first()
        extra["paused"] = freeze is not None
        if freeze is not None and can_rows:
            rows.append(_row(freeze, "Membership paused", "active", freeze.starts_at, section="pauses"))
    if module_enabled(space, "machines"):
        from apps.machines.models import CertificationGrant
        extra["certifications"] = CertificationGrant.objects.filter(membership=membership, revoked_at__isnull=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)).count()
    if feature_enabled(space, "membership.quizzes"):
        from apps.forms_quiz.models import QuizAttempt
        attempts = QuizAttempt.objects.filter(membership=membership)
        extra["quizzes_passed"] = attempts.filter(status="passed").values("quiz_id").distinct().count()
        if can_rows:
            rows += [_row(a, "Test awaiting grading", a.status, a.submitted_at, section="tests")
                     for a in attempts.filter(status="pending_review").order_by("-pk")[:ROWS]]
    if feature_enabled(space, "membership.lost_found"):
        claims = LostFoundItem.objects.filter(makerspace=space, claim_requested_by=user, status="found")
        extra["lost_found_claims"] = claims.count()
        if can_rows:
            rows += [_row(c, c.description, "claim_pending", c.claim_requested_at, section="lostfound") for c in claims[:ROWS]]
    count = sum(int(v) for k, v in extra.items() if k != "plan" and isinstance(v, (int, bool)) and v)
    return {"area": "membership", "count": count, "rows": rows if can_rows else None, "rows_visible": can_rows, **extra}
