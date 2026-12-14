from django.utils.translation import gettext
from apps.integrations.notification_cutover import guarded
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection, transaction

from apps.audit import services as audit
from .lifecycle_authority import require_platform_superadmin
from .lifecycle_purge_graph import _delete_object_graph
from .purge_object_receipts import reconcile_purge_objects, record_purge_object_receipts
from apps.makerspaces.storage_key_collectors import (
    collect_private_object_keys as _collect_storage_keys,
    collect_public_image_keys as _collect_public_image_keys,
)


from apps.events.profile_photos.purge_scope import presentation_purge_scope


@guarded()
def purge(makerspace, actor):
    require_platform_superadmin(actor)
    with presentation_purge_scope(makerspace.pk, actor=actor), transaction.atomic():
        locked = makerspace.__class__.objects.select_for_update().get(pk=makerspace.pk)
        if locked.archived_at is None:
            raise ValidationError(gettext("Cannot purge a makerspace that is not archived."))
        from .lifecycle_purge_money import require_money_settled
        require_money_settled(locked)
        # Capture the access decision and object locators from the locked row, never
        # the caller's potentially stale instance. Completion retains these facts.
        meta = _audit_meta(locked)
        storage_keys = _collect_storage_keys(locked)
        from .public_page_lifecycle import enqueue_tenant_pages
        enqueue_tenant_pages(locked)
        public_image_keys = _collect_public_image_keys(locked)
        source_id = locked.pk
        meta["storage_object_receipts"] = record_purge_object_receipts(source_id, storage_keys, public_image_keys)
        audit.record(actor, "makerspace.purge_started", makerspace=None, target=None, meta=meta)
        # One account per person: nobody is retired. People keep their accounts; the
        # tenant's rows on BOTH membership tracks go with the graph, under the exact
        # tenant-purge GUC the staff-track delete guard admits.
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', %s, true)", [str(locked.pk)])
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
            cursor.execute("SELECT set_config('app.tenant_purge_makerspace_id', '', true)")
        audit.record(actor, "makerspace.purged", makerspace=None, target=None, meta=meta)
        transaction.on_commit(lambda: reconcile_purge_objects(makerspace_id=source_id), robust=True)


def _audit_meta(makerspace):
    return {
        "makerspace_id": makerspace.pk,
        "name": makerspace.name,
        "slug": makerspace.slug,
    }
