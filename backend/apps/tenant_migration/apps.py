from django.apps import AppConfig


class TenantMigrationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.tenant_migration"

    def ready(self):
        from django.db.models.signals import pre_migrate
        from apps.separability.tombstones import register_separable_app

        register_separable_app("tenant_migration")
        from apps.tenant_migration import signals  # noqa: F401
        from . import http_tenant_checks, export_registry_checks  # noqa: F401
        from .selfhost_move_notifications import register as register_selfhost_move_source
        from .tenant_dump_upgrade import require_compatible_capture_catalogs

        register_selfhost_move_source()
        pre_migrate.connect(require_compatible_capture_catalogs, sender=self,
                            dispatch_uid="tenant-migration-compatible-capture-catalog")

