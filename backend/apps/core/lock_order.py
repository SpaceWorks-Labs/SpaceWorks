"""Repository-wide lock order for transactions that share tenant data.

Discover scope before locking and revalidate it under lock. Acquire only the required
levels and use the strongest needed lock on first acquisition. Name the intended table
in joined locking queries. Source admission, cutover and ingress replay are outer boundaries.

0. Audit advisory lock for sealing, key rotation and verification admission. Then PII
   fence: global, tenants by PK, accounts by PK. Device C5 fences after source admission.
1. WhatsApp sender advisory lock.
2. Makerspaces by PK: FOR UPDATE for purge, NO KEY UPDATE to serialize writers,
   KEY SHARE before children that write makerspace FKs, including audit.
3. Domain parents: series before occurrences, bookable spaces, card designs, channel
   settings, credential versions, senders, templates and email budget accounts.
   Messaging-settings advisory locks precede their rows.
4. Users.
5. Domain children: envelopes by PK before deliveries by PK, registrations and budget
   reservations. Job shells and campaigns precede deliveries/recipients. Machine jobs
   lock the request before its existing queue or machine scope when touching both.
6. Dependent rows: intents, correlation and probes, email logs, endpoint proofs,
   consent and suppression, receipts, media grants, inbox and device children.

Purge or uninstall entry point | Order
------------------------------ | -----
makerspaces.module_install.uninstall_module (console, CLI and API) | 2 before switch guards, domain pause updates and audit; precheck only reads
makerspaces.module_purge.purge_module (all plans) | 0 -> 2 -> applicable 3 (`purge_row_locks.lock_purge_parents`) -> 4 -> 5 (`lock_purge_children`) -> plan children and dependents; tests/makerspaces/test_purge_delete_order.py reads the order of every plan
makerspaces.module_purge_collectors_events.events_delete | Caller holds 0 -> 2 -> 3 (series/events) -> 4 before the event graph, registrations and EmailLog cleanup
makerspaces.module_purge_collectors_reimbursements.reimbursement_delete | Caller holds 0 -> 2 -> 3 (series/events) -> 4 before reimbursement graph
makerspaces.module_purge_collectors.notifications_delete | Caller holds 0 -> 2 -> 4 before inbox, notice and broadcast cleanup
makerspaces.capability_purge.purge_capability | 0 -> 2 -> 3 (card designs, when the capability owns them) -> 4 -> 5 (purchases or warranties) -> the selected capability graph
events.profile_photos.purge_scope.presentation_purge_scope (membership, account and tenant purge) | 0 -> 2 across source and host tenants -> 3 (series/events); caller clears selections at 5 after admission
integrations.messaging.purge.purge_channel | 2 -> 3 -> 5 (envelopes then deliveries) -> 6; module callers prelock 3 before 4
makerspaces.lifecycle_purge.purge (admin bulk, admin delete and console), space_controls.services_schedule.run_purge | Admit affected tenants before 0 -> 2 -> 3 (event, booking, notification and template parents, card designs) -> 4 (the acting superadmin, asked again) -> 5 (bookings, machines and operators, warranties, purchases, machine jobs, service queues, space notices, mail reservations, registrations) and the tenant graph, then the receipt advisory lock of purge_object_receipts
card_designs.org_default_locks (archive, pause, move, link change, purge, creating again) | 2 by PK for the changed space, the holder and the new home, before the first of them changes -> organization -> 3 (card design) -> pictures; `org_default_home.rehome` counts storage in both spaces
space_controls.tasks._record_schedule_failure | 2 -> control state -> audit for a failed purge attempt
accounts.account_deletion._attempt | 0 -> 2 -> organization authority -> 4 -> 5 -> 6
accounts.account_purge.purge_account / _scrub / _finish_tenant / _finish_global | 4 in the separate intent transaction; 0 -> 2 -> 3 when clearing presentation sources -> 4 -> 5 -> 6 for scrub and global finalization; 2 -> 4 for tenant completion
accounts.account_purge_aliases.shred_account_keys, saved_details.lifecycle.erase_account_vault | 0 (including exclusive account fence) -> 2 -> 3 (event series and occurrences) -> 4 -> account key and vault rows
accounts.account_purge_aliases.purge_alias_globals, account_purge_objects._locked | Inherit 0 -> 2 -> 4 before alias cleanup; 2 -> 6 for object receipts
integrations.notification_privacy.scrub_account / lock_account_deliveries | 0 -> 2 -> 5 -> 6 for standalone scrub; lifecycle callers prelock 0 -> 2 -> 4
events.services_write_boundary.write_boundary, programme_locks.lock_event, staged_forms.transactions.command, tasks_retention._retention_event, event_reimbursements.transactions.command | 0 -> 2 -> 3 (series/events) before locked admission and child rows
events.collaborator_services, events.services_series_collaboration, events.services_series_templates.extend_series | 2 -> 3 before collaboration rows, occurrence writes and audit
integrations.mail_providers.budget.reserve / settle / reconciliation.reconcile | 0 -> 2 -> 3 (budget account) -> 5 (envelopes/deliveries when relevant, reservation) -> 6 (log)

Events and Bookings site | Required levels
------------------------ | ---------------
events.services_station (rotate, reveal, disable, start_session, end_session), services_checkin_roster.issue_roster and offline sync | 2 -> 3 (series before occurrence) before station credentials, leases and revocations; offline admission takes 0 first
events.staged_forms.transactions.command, staged_forms.tasks.reconcile_event, staged_forms.upload_jobs.locked_asset | 0 -> 2 -> 3 (series before occurrence), then stage definitions, assignments, responses and assets as needed
events.tasks.extend_published_series (including failure recording), series_invites.add / revoke, services_series_* and passes.save_pass_type | 2 -> 3 (series, then any occurrences by PK) before domain rows and audit; fenced writers take 0 first
events.services_website, website_asset_cleanup.collect_unattached | 2 -> 3 (series before occurrence) -> page and site rows; fenced website writes take 0 first
events.services_badges, services_certificate_templates, certificates.signatory_commands.approve, services_broadcasts.locked_event (including scheduled release) | 2 -> 3 (series before occurrence) -> badge, design or campaign rows; fenced broadcast commands take 0 first
events.id_cards.reconcile_event / revoke, id_cards_roles.set_role | 0 for issuance -> 2 -> 3 (series before occurrence) -> card and registration rows as needed
card_designs.notifications.design_published | 0 -> 2 -> 3 (series, event, then design) -> card reconciliation
events.services_core._locked_event and services_write_boundary.write_boundary (registration, check-in, event lifecycle, programme, contribution and mentoring commands) | 2 -> 3 (series before occurrence); the fenced boundary takes 0 first and discovers all tenants before locking
events.collaborator_services, services_clone, services_staff_grants, services_images, online_delivery, short_links, profile_photos.deletion / erasure / purge_scope, tasks_retention | 2 -> 3 (series before occurrence) before dependent rows; take 0 first where fenced and all involved tenants by PK
bookings.services_bookings._locked_space / _locked_booking and services_broadcasts.locked_space | 2 -> 3 (bookable space), then user, booking or campaign rows as applicable
bookings.services_spaces, services_gallery, services_images, services_staff_grants, services_departure and services_website | 2 -> 3 (bookable space) before dependent rows
bookings.loan_context_services.mutate, events.loan_context_services.mutate, events.booking_decision_service._create_once | 2 -> 3 (resources by PK, with series first for events), then booking, registration or loan rows; booking decisions take 0 first

The integration lock order is documented in core.makerspace_admission.
"""
from contextlib import ExitStack, contextmanager

from django.conf import settings
from django.db import connections, router, transaction
from django.db.transaction import TransactionManagementError

from .makerspace_admission import (
    admission_scope, assert_gates, existing_writes, pending_writes, require_servable, retain_admission, write_ids,
)


AUDIT_SCOPE_LOCK_NAMESPACE = 734_320
AUDIT_SCOPE_LOCK_RANK = (0, 0)
# Test suites may install an observer. Production retains no admission history.
_write_admission_observer = None


def lock_audit_scope(makerspace_id):
    """Serialize a transactional audit snapshot with sealers and anchor writers."""
    connection = connections["default"]
    if not connection.in_atomic_block:
        raise TransactionManagementError("Audit scope locks require a transaction.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)",
                       [AUDIT_SCOPE_LOCK_NAMESPACE, int(makerspace_id or 0)])


# PostgreSQL table names for the hierarchy above, independent of optional Django models.
ROW_LOCK_LEVELS = {
    2: ("makerspaces_makerspace",),
    3: (
        "accounts_platformattestationsettings", "bookings_bookablespace", "card_designs_carddesign",
        "events_eventseries", "events_event", "integrations_channelconfiguration",
        "integrations_notificationcredentialversion", "integrations_messagingsenderidentity",
        "integrations_messagingsendercredential", "integrations_makerspacemessagingsettings",
        "integrations_reminderroutingsettings", "integrations_notificationtimingpolicy",
        "integrations_chattemplate", "integrations_emailtemplate", "integrations_machinetypeemailtemplate",
        "integrations_whatsapptemplate", "integrations_whatsapptemplatebinding", "integrations_organizationemailsender",
        "integrations_platformemailsettings", "integrations_platformpushsettings", "integrations_platformsmssettings",
        "integrations_platformwhatsappsettings", "operations_cloudemailbudgetaccount",
    ),
    4: ("accounts_user",),
    5: (
        "bookings_booking", "events_eventregistration", "integrations_broadcastcampaign",
        "integrations_messagingdelivery", "integrations_notificationenvelope", "integrations_notificationdelivery",
        "machines_machine", "machines_machineservicerequest", "machines_machineoperator", "machines_servicequeue",
        "notifications_spacenotice", "operations_cloudemailreservation", "procurement_tobuyitem", "warranty_warranty",
    ),
    6: (
        "integrations_broadcastdelivery", "integrations_documentemailintent", "integrations_emaillog",
        "integrations_emailproviderwebhookreceipt", "integrations_messagingconsent",
        "integrations_messagingrecipientcorrelation", "integrations_messagingsuppression",
        "integrations_notificationendpoint", "integrations_notificationendpointchallenge",
        "integrations_notificationmediagrant", "integrations_pushdevice",
        "integrations_pushdeliveryattempt", "notifications_memberpushdelivery", "notifications_notificationinboxrow",
        "devices_devicecommand", "devices_deviceenrollment", "devices_deviceevent", "devices_devicerequestnonce",
        "backup_restorerollbackobject", "evidence_evidenceabandoneduploadreceipt", "evidence_evidencephoto",
        "evidence_evidenceobjectretentionstate", "machines_servicerequestfile", "procurement_tobuyreceipt",
        "warranty_warrantydocument",
    ),
}

# The successor rows below need their prerequisite acquired first when both are needed.
LOCK_SUCCESSORS = {
    "events_eventseries": {"events_event"},
    "integrations_notificationenvelope": {"integrations_notificationdelivery"},
    "integrations_broadcastcampaign": {"integrations_broadcastdelivery"},
    "messaging_settings": {
        "integrations_makerspacemessagingsettings", "integrations_platformsmssettings",
        "integrations_platformwhatsappsettings", "integrations_messagingsenderidentity",
    },
}

# These rows are acquired in ascending PK order within each table.
PK_ORDERED_TABLES = frozenset((*ROW_LOCK_LEVELS[2], *ROW_LOCK_LEVELS[3],
                               "integrations_notificationenvelope", "integrations_notificationdelivery"))


def enter_pii_fence(makerspace_ids, *, using="default", nowait=False):
    """Acquire the shared global fence and then each declared tenant fence by PK."""
    from apps.encryption.write_fence import lock_shared_pii_fences
    lock_shared_pii_fences(makerspace_ids, using=using, nowait=nowait)


def _makerspace_rows(ids, *, role, using, rows=None, nowait=False, pii_tenants=None):
    from apps.makerspaces.models import Makerspace
    writes = pending_writes(ids, role, using)
    if writes:
        existing_writes(writes, using)
        assert_gates(writes)
    fence_ids = ids if pii_tenants is None else pii_tenants
    if fence_ids:
        enter_pii_fence(fence_ids, using=using, nowait=nowait)
    rows = Makerspace.objects.all() if rows is None else rows
    return rows.using(using).filter(pk__in=ids).order_by("pk"), writes


def lock_makerspace_rows(makerspace_ids, *, role, no_key=False, nowait=False, rows=None,
                        pii_tenants=None, paid_settlement=False, archived_cleanup=(), control_repair=False):
    """Lock and admit write-role tenants before returning the composable queryset."""
    using = _write_database(rows) if rows is not None else "default"
    ids = set(makerspace_ids) - {None}
    spaces, writes = _makerspace_rows(ids, role=role, using=using, rows=rows, nowait=nowait, pii_tenants=pii_tenants)
    locked = spaces.select_for_update(no_key=no_key, nowait=nowait, of=("self",))
    if writes:
        fresh = {row.pk: row for row in _acquire_rows(locked, writes=writes)}
        require_servable(fresh, writes, paid_settlement=paid_settlement, archived_cleanup=archived_cleanup,
                         control_repair=control_repair)
    if _write_admission_observer is not None:
        if writes:
            kinds = {pk: "archived_cleanup" if pk in archived_cleanup and row.archived_at else "write"
                     for pk, row in fresh.items() if pk in writes}
            _write_admission_observer.record(using, kinds, kinds)
        else:
            _write_admission_observer.watch_rows(using, role, locked)
    return locked


def _acquire_rows(rows, *, writes, key_share=False):
    """Recheck the gate after acquiring the lock that serializes operator changes."""
    if key_share:
        using = rows.db
        sql, params = rows.query.get_compiler(using=using).as_sql()
        with connections[using].cursor() as cursor:
            cursor.execute(sql + " FOR KEY SHARE", params)
            locked = [row[0] for row in cursor.fetchall()]
    else:
        locked = list(rows)
    assert_gates(writes)
    return locked


def lock_makerspace(makerspace_id, *, role, no_key=False, nowait=False):
    """Return the freshly locked makerspace row."""
    return lock_makerspace_rows((makerspace_id,), role=role, no_key=no_key, nowait=nowait).get()


def lock_related_makerspaces(rows, *, role, tenant_field="makerspace_id", no_key=False):
    """Replace an implicit joined tenant lock with a lock before the dependent rows."""
    using = _write_database(rows)
    rows = rows.using(using)
    ids = set(rows.order_by().values_list(tenant_field, flat=True)) - {None}
    list(lock_makerspace_rows(ids, role=role, no_key=no_key, rows=_spaces_using(using)))
    return rows.filter(**{f"{tenant_field}__in": ids})


def _spaces_using(using):
    from apps.makerspaces.models import Makerspace
    return Makerspace.objects.using(using)


def _write_database(rows):
    return rows._db or router.db_for_write(rows.model, **rows._hints)


def lock_makerspaces(makerspace_ids, *, role, using="default", serialize=False, for_pii=False, pii_tenants=None):
    """Lock makerspaces by PK for FK writes or for scoped key serialization."""
    ids = set(makerspace_ids) - {None}
    if not ids:
        write_ids(ids, role)
        return
    connection = connections[using]
    if not connection.in_atomic_block:
        raise TransactionManagementError("Makerspace locks require a transaction.")
    if for_pii and settings.PII_ENCRYPTION_ENABLED:
        from apps.encryption.preparation import active_preparation
        serialize = serialize or not active_preparation()
    if serialize:
        list(lock_makerspace_rows(ids, role=role, no_key=True, rows=_spaces_using(using), pii_tenants=pii_tenants))
        return
    spaces, writes = _makerspace_rows(ids, role=role, using=using, pii_tenants=pii_tenants)
    locked_ids = ids
    if connection.vendor == "postgresql":
        locked_ids = _acquire_rows(spaces.values_list("pk", flat=True), writes=writes, key_share=True)
    if writes:
        require_servable(spaces.in_bulk(locked_ids), writes)
    if _write_admission_observer is not None:
        _write_admission_observer.record(using, role, locked_ids)


def lock_audited_rows(rows, *, role, tenant_field="makerspace_id", for_pii=False, **lock_options):
    """Take KEY SHARE on the selected rows' tenants before locking their children."""
    from django.db.models import Q

    using = _write_database(rows)
    rows = rows.using(using)
    candidates = set(rows.order_by().values_list(tenant_field, flat=True).distinct())
    lock_makerspaces(candidates, role=role, using=using, for_pii=for_pii)
    scope = Q(**{f"{tenant_field}__in": candidates - {None}})
    if None in candidates:
        scope |= Q(**{f"{tenant_field}__isnull": True})
    return rows.filter(scope).select_for_update(**lock_options)


def lock_domain_parent(makerspace_ids, parents, *, role, strength="no_key", nowait=False,
                       nowait_makerspaces=None, skip_locked=False, tenant_field="makerspace_id",
                       pii_tenants=None):
    """Lock tenants now. Evaluate parents immediately by PK. Use tenant_field=None for global parents."""
    if strength not in {"key_share", "no_key", "update"}:
        raise ValueError("Unknown makerspace lock strength.")
    parents = parents.order_by("pk").select_for_update(nowait=nowait, skip_locked=skip_locked, of=("self",))
    using = parents.db
    if not connections[using].in_atomic_block:
        raise TransactionManagementError("Domain parent locks require a transaction.")
    ids = set(makerspace_ids) - {None}
    tenant_nowait = nowait if nowait_makerspaces is None else nowait_makerspaces
    if strength == "key_share":
        if tenant_nowait:
            raise ValueError("NOWAIT requires a makerspace write lock.")
        lock_makerspaces(ids, role=role, using=using, pii_tenants=pii_tenants)
    else:
        list(lock_makerspace_rows(ids, role=role, no_key=strength == "no_key", nowait=tenant_nowait,
                                 rows=_spaces_using(using), pii_tenants=pii_tenants))
    parents = parents.using(using)
    return parents.filter(**{f"{tenant_field}__in": ids}) if tenant_field else parents


@contextmanager
def makerspace_write_boundary(makerspace_ids, *, role, pii_tenants=None, nowait=False, no_key=True,
                              before_rows=None, paid_settlement=False, archived_cleanup=()):
    """Hold source gates through commit and admit writers under the row locks."""
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write

    ids = set(makerspace_ids) - {None}
    writes = write_ids(ids, role)
    if not writes or not set(archived_cleanup) <= set(writes):
        raise ValueError("A write boundary requires write tenants, including any archived cleanup.")
    with ExitStack() as stack:
        spaces = existing_writes(writes, "default")
        for pk in writes:
            with admission_scope(pk):
                stack.enter_context(http_boundary_tenant_write(pk))
        require_servable(spaces, writes, paid_settlement=paid_settlement, archived_cleanup=archived_cleanup)
        stack.enter_context(transaction.atomic())
        if before_rows is not None:
            before_rows(stack)
        locked = lock_makerspace_rows(ids, role=role, no_key=no_key, nowait=nowait, pii_tenants=pii_tenants,
                                      paid_settlement=paid_settlement, archived_cleanup=archived_cleanup)
        with retain_admission(writes):
            yield {row.pk: row for row in locked}
