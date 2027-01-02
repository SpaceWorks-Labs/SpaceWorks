"""What repeats in a person's name ends with their account (decision 2264).

A pledge raises a new charge every period and a report schedule mails every week. Once the account is closed
nobody can pay, read or stop them, so account deletion ends them in its own transaction. What was already
raised or paid stays as it is.

``tests/accounts/test_repeating_ends.py`` fails when a model gains a repeating column and is in neither list.
No payment provider holds a subscription for a person here: every period is a separate charge of ours. A
provider-side subscription would also have to be cancelled there, after the commit and with a retry.
"""

from django.db.models import Q

#: model -> what ends it when the account is deleted
ENDED = {
    "payments.DonationPledge": "end_repeating cancels it",
    "operations.ReportSchedule": "end_repeating switches off the person's own and drops their address from the others",
    "makerspaces.MembershipTerm": "account_deletion._depart revokes the membership, which cancels its terms and renewals",
    "makerspaces.MakerspaceMembership": "account_deletion._depart sets renewal_cancelled_at and revokes it",
}
#: model -> why it goes on: it belongs to the space, or it does not start anything for a person
NOT_THEIRS = {
    "events.EventSeries": "The space's own event dates; the creator is only recorded.",
    "maintenance.MaintenanceSchedule": "Servicing of the space's machine; the creator is only recorded.",
    "maintenance.SubjectMaintenanceSchedule": "Servicing of the space's tools and rooms; no account.",
    "operations.StocktakeSchedule": "The space's own counting; no account.",
    "operations.ReminderSchedule": "One reminder per loan, booking or watch, checked against that row when it is due.",
    "backup.PlatformBackupSettings": "The deployment's own restore drills.",
    "makerspaces.MembershipPlan": "The offer; a person's use of it is a MembershipTerm.",
    "makerspaces.VolunteerCredit": "A credit used once on one renewal.",
    "makerspaces.MakerspaceLoanPolicy": "Rules for extending a loan; a person asks each time.",
    "inventory.Category": "How often a loan may be extended.",
    "inventory.InventoryProduct": "How often a loan may be extended.",
    "hardware_requests.HardwareRequest": "How often this loan was extended; an open loan blocks deletion.",
    "payments.Donation": "One gift of one pledge period; it repeats nothing.",
    "payments.MakerspaceBillingSettings": "The space's own billing choices.",
    "bookings.OrganizationHoursLedger": "Hours an organization used in one period.",
    "managed_hosting.HostingInvoice": "One bill to a hosted space.",
    "oauth2_provider.DeviceGrant": "The polling pause of one sign-in.",
}


def end_repeating(user_ids, makerspace_ids, *, actor, own=None):
    """End it in these spaces. The caller holds the space rows; running it twice changes nothing.

    ``own`` holds the e-mail addresses the person proved (``OwnAddresses``). Pledges made with one without signing in
    end too: their contact details go, so nobody could be asked to pay (decision 2287).
    """
    end_pledges(user_ids, makerspace_ids, actor=actor, own=own)
    _end_report_schedules(user_ids, makerspace_ids, actor, own)


def end_pledges(user_ids, makerspace_ids, *, actor, own=None):
    from apps.accounts.address_records import address_pks
    from apps.payments.donations.pledges import cancel_locked
    from apps.payments.models import DonationPledge

    typed = {pk for space in makerspace_ids for pk in address_pks("payments.DonationPledge", own, space)}
    rows = DonationPledge.objects.select_for_update(of=("self",)).filter(
        Q(donor_id__in=user_ids) | Q(pk__in=typed), makerspace_id__in=makerspace_ids).exclude(status=DonationPledge.Status.CANCELLED)
    for pledge in rows.order_by("makerspace_id", "pk"):
        cancel_locked(pledge, actor=actor)


def _end_report_schedules(user_ids, makerspace_ids, actor, own):
    from apps.audit import services as audit
    from apps.operations.models import ReportSchedule
    from apps.operations.report_schedule_holders import LACKS_ACTION, tell_managers

    rows = ReportSchedule.objects.select_for_update(of=("self",)).filter(makerspace_id__in=makerspace_ids)
    for schedule in rows.order_by("makerspace_id", "pk"):
        fields = []
        if schedule.is_active and schedule.created_by_id in user_ids:
            schedule.is_active = False
            fields.append("is_active")
            tell_managers(schedule, LACKS_ACTION)  # the runner never looks at it again
        kept = [email for email in schedule.recipient_emails or [] if not (own and own.owns(email, schedule.updated_at))]
        if len(kept) != len(schedule.recipient_emails or []):
            schedule.recipient_emails = kept
            fields.append("recipient_emails")
        if fields:
            schedule.save(update_fields=[*fields, "updated_at"])
            audit.record(actor, "report_schedule.updated", makerspace=schedule.makerspace, target=schedule,
                         meta={"schedule_id": schedule.pk, "report_key": schedule.report_key})


def _gone(path):
    """The account at ``path`` was deleted, or was merged into one that was."""
    return (Q(**{f"{path}__deletion_requested_at__isnull": False})
            | Q(**{f"{path}__merged_into__deletion_requested_at__isnull": False}))


def end_for_deleted_accounts(counts, *, without=()):
    """The upgrade step for accounts deleted before this rule, and for rows a restored backup brought back.

    Part of the daily purge job. A second run finds nothing left to end. ``without``: accounts whose deletion may still
    be called off, so nothing of theirs ends today.
    """
    from apps.core.lock_order import lock_makerspace_rows
    from apps.operations.models import ReportSchedule
    from apps.operations.sweep_isolation import keep_going
    from apps.payments.models import DonationPledge
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    people = {}
    pledges = DonationPledge.objects.filter(_gone("donor")).exclude(status=DonationPledge.Status.CANCELLED)
    schedules = ReportSchedule.objects.filter(_gone("created_by"), is_active=True)
    for tenant, user_id in [*pledges.values_list("makerspace_id", "donor_id"),
                            *schedules.values_list("makerspace_id", "created_by_id")]:
        if user_id not in without:
            people.setdefault(tenant, set()).add(user_id)
    for tenant in sorted(people):
        with (keep_going("account_repeating_ends", makerspace_id=tenant),
              fanout_tenant_write(tenant, operation="account_purge", counts=counts) as allowed):
            if allowed:
                lock_makerspace_rows((tenant,), role="write", archived_cleanup=(tenant,)).get()
                end_repeating(people[tenant], (tenant,), actor=None)
