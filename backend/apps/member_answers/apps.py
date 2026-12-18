from django.apps import AppConfig


class MemberAnswersConfig(AppConfig):
    """Durable member answers (join package, decisions 7 and 10).

    A member's answers to the join/renewal form, kept on the MEMBERSHIP by question key (encrypted with the scoped
    PII mechanism), so a question added to the form later can be compared with what the member already told the
    space ("complete your details"). The per-request snapshot stays the audit record and version.

    Switched by `membership.member_answers` / `membership.details_gate_access` (no module key of its own). It is a
    CORE app, never separable: it holds encrypted personal data that must stay readable, erasable and exportable.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.member_answers"
    verbose_name = "Durable member answers"

    def ready(self):
        from apps.member_answers.predicates import register_predicate
        register_predicate()
        from apps.member_answers.hooks import subscribe
        subscribe()
        from apps.member_answers.notifications import register as register_details_notifications
        register_details_notifications()
