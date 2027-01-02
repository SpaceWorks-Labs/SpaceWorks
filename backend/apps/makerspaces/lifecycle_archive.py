"""Makerspace archive and recovery lifecycle."""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.servability import is_servable
from .lifecycle_authority import require_platform_superadmin


def archive_impact(makerspace):
    """Unsettled money that archiving this makerspace would make harder to reach."""
    from apps.payments.member_scope import reach_payment_hosts
    from apps.payments.models import Payment

    reach_payment_hosts(makerspace.pk, status=Payment.Status.PENDING)
    owned_pending = Payment.objects.filter(
        makerspace=makerspace,
        status=Payment.Status.PENDING,
    ).count()
    routed_pending = Payment.objects.filter(
        via_makerspace=makerspace,
        status=Payment.Status.PENDING,
    ).exclude(makerspace=makerspace).count()
    # Event payout obligations are money the space owes members. Recording a payout
    # needs a servable space, so archiving pauses settlement until it is restored.
    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    unpaid_event_payouts = EventPayoutObligation.objects.filter(
        makerspace=makerspace, state="open", approved_minor__gt=0,
    ).count()
    return {
        "owned_pending": owned_pending,
        "routed_pending": routed_pending,
        "total_pending": owned_pending + routed_pending,
        "unpaid_event_payouts": unpaid_event_payouts,
    }


def lock_space_and_card_home(makerspace_id, *, in_use):
    """The space's row, for a change after which it is in use or not. An organisation's default card may move with
    that change, so the other space the move writes in is locked here too, in PK order."""
    from apps.card_designs.org_default_locks import lock_for_use_change
    lock_for_use_change(makerspace_id, in_use=in_use)
    return lock_makerspace(makerspace_id, role="lock_only")


def archive(makerspace, actor):
    from apps.makerspaces.archive_requests import direct_archive

    return direct_archive(makerspace, actor)


def _archive_locked(makerspace, actor, *, archived_at):
    if not is_servable(makerspace):
        raise ValidationError(gettext("Makerspace is not available for archival."))

    # This is an advisory snapshot: payment creation does not universally take
    # this lock, so a concurrent insert can change the count before commit.
    impact = archive_impact(makerspace)
    from apps.space_controls.held_mail import cancel_held_mail
    from apps.space_controls.held_notices import cancel_held_notices
    cancel_held_notices(makerspace, actor)  # while the space is still live, see its module
    makerspace.archived_at = archived_at
    makerspace.archived_by = actor
    makerspace.public_inventory_enabled = False
    makerspace.save(
        update_fields=["archived_at", "archived_by", "public_inventory_enabled"]
    )
    audit.record(
        actor,
        "makerspace.archived",
        makerspace=makerspace,
        target=makerspace,
        meta=impact,
    )
    cancel_held_mail(makerspace, actor)
    from apps.card_designs.org_default_home import follow_space_use
    follow_space_use(actor, makerspace.pk)  # also the move to another server (cutover archives here)
    return makerspace


def unarchive(makerspace, actor):
    require_platform_superadmin(actor)
    with transaction.atomic():
        locked = lock_space_and_card_home(makerspace.pk, in_use=True)
        if locked.archived_at is None:
            raise ValidationError(gettext("Makerspace is not archived."))
        from apps.tenant_migration.cutover import has_active_migrated_out_handoff

        if has_active_migrated_out_handoff(locked.pk):
            raise ValidationError(
                gettext("A migrated-out makerspace can only be reopened with a signed abort receipt.")
            )

        locked.archived_at = None
        locked.archived_by = None
        locked.save(update_fields=["archived_at", "archived_by"])
        audit.record(actor, "makerspace.unarchived", makerspace=locked, target=locked)
        from apps.space_controls.held_mail import cancel_held_mail, close_unknown_mail
        from apps.space_controls.held_notices import cancel_held_notices
        cancel_held_notices(locked, actor)
        cancel_held_mail(locked, actor)
        close_unknown_mail(locked, actor)
        from apps.card_designs.org_default_home import follow_space_use
        follow_space_use(actor, locked.pk)
        return locked
