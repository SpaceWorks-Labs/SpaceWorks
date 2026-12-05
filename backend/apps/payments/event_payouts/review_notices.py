"""Core finance payee-review queue; independent of Events and the optional inbox."""
from django.utils.translation import gettext
from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.models import MakerspaceMembership
from apps.organizations.models import OrganizationMembership
from apps.integrations.recipients_owners import eligible_owner
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_sources import NotificationSource
from apps.makerspaces.servability import is_servable
from .obligation_models import EventPayoutObligation

EVENT = "event_payout.payee_review_required"


def reviewers(space):
    from apps.integrations.recipients import has_selection, selected_user_ids
    local = rbac.scope_notification_policy(MakerspaceMembership.staff_tracks.all(), makerspace_id=space.pk)
    organizations = rbac.scope_notification_policy(OrganizationMembership.objects.all(),
        makerspace_id=space.pk, field="organization__makerspace_links__makerspace_id")
    ids = set(local.filter(status="active", receives_notifications=True).values_list("user_id", flat=True))
    ids.update(organizations.filter(status="active").values_list("user_id", flat=True))
    if has_selection(space, "payments", EVENT):
        ids.intersection_update(selected_user_ids(space, "payments", EVENT))
    return [user for user in User.objects.filter(pk__in=ids).order_by("pk")
        if eligible_owner(space, user.pk) and not user.must_change_password
        and not local.filter(user=user).exclude(status="active", receives_notifications=True).exists()
        and rbac.can(user, rbac.Action.VIEW_FINANCE, space.pk)]


def enqueue_locked(obligation, payee):
    for user in reviewers(obligation.makerspace):
        if user.pk == obligation.owner_member_id:
            continue
        emit(makerspace=obligation.makerspace, recipient=user, feature="payments", stream="payments", event=EVENT,
            audience="staff", source_kind="finance.event_payout.review", source_id=str(obligation.pk),
            revision=str(obligation.version), subject=obligation,
            dedup_key=f"payee-review:{obligation.pk}:{payee.pk}:{payee.version}:{user.pk}",
            context={"payee_revision_id": str(payee.pk), "payee_version": payee.version},
            rendered=lambda: {"subject": gettext("Payee details await review"),
                "text": gettext("Sign in to review the finance queue."), "link": "/admin/finance/event-payouts"})


def eligible(envelope):
    row = rbac.scope_notification_policy(EventPayoutObligation.objects.select_related("makerspace"),
        makerspace_id=envelope.makerspace_id).filter(pk=envelope.source_id).first()
    if row is None or not is_servable(row.makerspace) or str(row.version) != envelope.revision:
        return False
    if row.owner_member_id == envelope.recipient_id or envelope.recipient_id not in {u.pk for u in reviewers(row.makerspace)}:
        return False
    return row.payee_revisions.filter(pk=envelope.context["payee_revision_id"], version=envelope.context["payee_version"],
        state="current", verified_at__isnull=True).exists()


def render(envelope):
    from apps.integrations.notification_catalog_money import render as private_template
    return private_template(envelope, "/admin/finance/event-payouts")


NOTICE_SOURCE = NotificationSource(eligible, render)
