from contextlib import contextmanager

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows
from apps.core.makerspace_admission import archived_write_authority
from apps.events.profile_photos.purge_scope import presentation_purge_scope, purge_dependency_scope
from apps.integrations.notification_cutover import guarded
from apps.makerspaces.models import Makerspace
from apps.makerspaces.storage_key_collectors import (
    collect_private_object_keys as _collect_storage_keys,
    collect_public_image_keys as _collect_public_image_keys,
)

from .lifecycle_authority import require_current_platform_superadmin, require_platform_superadmin
from .lifecycle_purge_graph import _delete_object_graph
from .purge_object_receipts import reconcile_purge_objects, record_purge_object_receipts


@contextmanager
def tenant_purge_scope(makerspace_id):
    from apps.events.credentials.errors import ProgrammeConflict

    with purge_dependency_scope():
        writers = _event_purge_writers(makerspace_id)
    from apps.card_designs.org_default_locks import homes_after_purge
    with presentation_purge_scope(makerspace_id, include_hosted=True, purge_writers=writers,
                                  card_homes=homes_after_purge(makerspace_id)) as clear_presentations:
        space = lock_makerspace_rows((makerspace_id,), role="lock_only").first()
        with purge_dependency_scope():
            current_writers = _event_purge_writers(makerspace_id)
        if not current_writers <= writers:
            raise ProgrammeConflict(gettext("Event ownership changed. Retry the command."), code="subject_changed")
        yield space, clear_presentations


def _event_purge_writers(tenant_id):
    """Find the other owners of collaboration rows and registration references."""
    from apps.events.models import EventCollaborator, EventRegistration, EventSeriesCollaborator

    collaborators = EventCollaborator.objects.filter(
        Q(makerspace_id=tenant_id) | Q(source_series_collaboration__makerspace_id=tenant_id)
        | Q(event__makerspace_id=tenant_id),
    ).values_list("event__makerspace_id", "makerspace_id")
    series = EventSeriesCollaborator.objects.filter(
        Q(makerspace_id=tenant_id) | Q(series__makerspace_id=tenant_id),
    ).values_list("series__makerspace_id", "makerspace_id")
    registrations = EventRegistration.objects.filter(
        Q(host_waiver__makerspace_id=tenant_id) | Q(registered_via_makerspace_id=tenant_id)
        | Q(payment_via_makerspace_id=tenant_id),
    ).values_list("event__makerspace_id", flat=True)
    return ({pk for pairs in (collaborators, series) for owners in pairs for pk in owners}
            | set(registrations)) - {tenant_id}


@guarded()
def purge(makerspace, actor, *, confirm_moved=False, confirm_hosting_money=False):
    require_platform_superadmin(actor)
    with tenant_purge_scope(makerspace.pk) as (locked, clear_presentations):
        if locked is None:
            raise Makerspace.DoesNotExist
        purge_locked(locked, actor, clear_presentations, confirm_moved=confirm_moved,
                     confirm_hosting_money=confirm_hosting_money)


def purge_locked(locked, actor, clear_presentations, *, confirm_moved=False, confirm_hosting_money=False):
    """Shared deletion body. The caller holds tenant_purge_scope. `confirm_moved`: somebody knows that this space moved.
    `confirm_hosting_money`: the superadmin settles what the platform owes this space outside the app."""
    actor = require_current_platform_superadmin(actor)  # refused before anything is read; locked in the lock order below
    if locked.lifecycle_state == Makerspace.LifecycleState.ABORTED:
        # Its money is the old server's: the copy here never collected or owed anything, so no money check.
        from apps.tenant_migration.aborted_import_purge import require_signed_abort
        require_signed_abort(locked)
    else:
        if locked.archived_at is None or locked.lifecycle_state != Makerspace.LifecycleState.ACTIVE:
            raise ValidationError(gettext("Cannot purge a makerspace that is not archived."))
        from apps.tenant_migration.moved_out_notice import require_confirmed
        require_confirmed(locked, confirm_moved)
        from .lifecycle_purge_money import require_money_settled
        require_money_settled(locked)
        from apps.managed_hosting import purge_hold
        purge_hold.require_returned(locked, actor, confirm_hosting_money)
    from apps.card_designs.org_default_home import rehome_before_purge
    rehome_before_purge(actor, locked.pk)
    # The exact guard admits staff-track deletion and scopes all cascade writes.
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', %s, true)", [str(locked.pk)])
    with archived_write_authority(locked, "purge"):
        _purge_admitted(locked, actor, clear_presentations)


def _purge_admitted(locked, actor, clear_presentations):
    from apps.tenant_migration.selfhost_move import purge_selfhost_move_artifacts
    from .purge_events_programme import lock_event_parents
    from .module_purge_collectors_single_model import lock_booking_parents, lock_booking_rows
    from apps.integrations.notification_privacy import lock_channel_purge_settings
    from apps.integrations.notification_enums import NotificationChannel
    from .purge_row_locks import lock_template_parents, lock_tenant_child_rows
    lock_event_parents(locked)
    lock_booking_parents(locked)
    lock_channel_purge_settings(locked, *NotificationChannel.values)
    lock_template_parents(locked)
    # Accounts come after those parents. Nothing is deleted yet, so a superadmin demoted meanwhile is still refused.
    imported_people = ()
    if locked.lifecycle_state == Makerspace.LifecycleState.ABORTED:
        from apps.tenant_migration.aborted_import_purge import lock_imported_people
        imported_people = lock_imported_people(locked, actor)
    actor = require_current_platform_superadmin(actor, lock=True)
    lock_booking_rows(locked)
    lock_tenant_child_rows(locked)
    if clear_presentations is not None:
        clear_presentations(actor)
    # Capture the access decision and object locators from the locked row, never
    # the caller's potentially stale instance. Completion retains these facts.
    meta = _audit_meta(locked)
    storage_keys = _collect_storage_keys(locked)
    from .public_page_lifecycle import enqueue_tenant_pages
    enqueue_tenant_pages(locked)
    public_image_keys = _collect_public_image_keys(locked)
    if locked.lifecycle_state == Makerspace.LifecycleState.ABORTED:
        from .lifecycle_purge_money import unsettled_money
        meta["unsettled_money"] = unsettled_money(locked)
    source_id = locked.pk
    audit.record(actor, "makerspace.purge_started", makerspace=None, target=None, meta=meta)
    # The graph removes document intents through payments and machine jobs. Lock
    # its registrations first, including other hosts' rows whose links to this space are cleared.
    from apps.events.models import EventRegistration
    registrations = EventRegistration.objects.filter(
        Q(event__makerspace=locked) | Q(host_waiver__makerspace=locked)
        | Q(registered_via_makerspace=locked) | Q(payment_via_makerspace=locked))
    list(registrations.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
    purge_selfhost_move_artifacts(locked, actor)
    _delete_object_graph(locked)
    # A bulk admin action can purge several tenants inside one transaction.
    # Evaluate this tenant's deferred deletion guards before the next GUC.
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
        if settings.MANAGED_POSTGRES:
            cursor.execute("SET LOCAL app.allow_immutable_delete = 'off'")
        else:
            cursor.execute("SET LOCAL session_replication_role = 'origin'")
    if imported_people:
        from apps.tenant_migration.aborted_import_purge import delete_imported_people
        with purge_dependency_scope():
            meta["deleted_user_ids"] = delete_imported_people(imported_people, source_id)
        meta["people_deleted"] = len(meta["deleted_user_ids"])
        meta["people_kept"] = len(imported_people) - meta["people_deleted"]
    # Only now, with the space and its people gone, does a row that names one of its files belong to somebody else.
    meta["storage_object_receipts"] = record_purge_object_receipts(source_id, storage_keys, public_image_keys)
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', '', true)")
    audit.record(actor, "makerspace.purged", makerspace=None, target=None, meta=meta)
    transaction.on_commit(lambda: reconcile_purge_objects(makerspace_id=source_id), robust=True)


def _audit_meta(makerspace):
    return {
        "makerspace_id": makerspace.pk,
        "name": makerspace.name,
        "slug": makerspace.slug,
    }
