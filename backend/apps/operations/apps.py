from django.apps import AppConfig


class OperationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.operations"

    def ready(self):
        from django.conf import settings
        from .cloud_jobs import outcomes  # noqa: F401 - register scheduler checks
        if getattr(settings, "SPACEWORKS_DEPLOYMENT_MODE", "host") == "managed":
            from .cloud_runtime import install
            install()
            if settings.SPACEWORKS_DEPLOYMENT_PROFILE == "free":
                from .free_runtime import install as install_free
                install_free()
        elif getattr(settings, "STORAGE_CAPABILITIES_FILE", ""):
            from .cloud_jobs.catalog import STORAGE_QUALIFICATION
            from .cloud_jobs.contracts import install_admission, install_chunk
            from .cloud_runtime import check
            from .storage_qualification import refresh_chunk

            install_admission(check)
            install_chunk(STORAGE_QUALIFICATION[0], refresh_chunk)
        from apps.operations import report_coverage  # noqa: F401
        from .notifications_p2_alerts import register
        register()
        from .notifications_p2_reports import register as register_report_notifications
        register_report_notifications()
        from .report_delivery_mail import register as register_report_mail
        register_report_mail()
        from .notice_wiring import register as register_wiring_notices  # decision 976
        register_wiring_notices()
        from .notice_wiring_signals import register as register_wiring_signals
        register_wiring_signals()
        from apps.operations import report_validation  # noqa: F401
