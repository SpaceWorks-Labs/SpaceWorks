from django.apps import AppConfig


class MaintenanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.maintenance"

    def ready(self):
        from apps.separability.tombstones import register_separable_app

        register_separable_app("maintenance")
        # L16: the issue-report notification source (recovery re-checks live authority).
        from .repairs.notify import register

        register()
        # The mail outbox reports a technician email's final answer back to its dispatch row.
        from .repairs.channels import register_mail as register_dispatch_mail

        register_dispatch_mail()
        # persona-fx-machines F1: the booking staff summary when a machine goes out of service.
        from .repairs.machine_outage_notices import register as register_machine_outage

        register_machine_outage()
        # GAP2 M2: item and room maintenance reminders (delivery re-checks the occurrence).
        from .reminders_subjects import register as register_subject_reminders

        register_subject_reminders()
        # Decision 223: the incident register's staff notice (recovery re-checks live authority).
        from .incidents.notify import register as register_incidents

        register_incidents()
        # persona-fx-workshop F12: the follow-up assignee's own notices.
        from .incidents.action_notices import register as register_incident_actions

        register_incident_actions()
