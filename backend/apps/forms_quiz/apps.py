from django.apps import AppConfig


class FormsQuizConfig(AppConfig):
    """Tests and quizzes built on the form engine (JOIN-B, decisions 975/8, 975/9, 975/14).

    A `Quiz` is a v2 form validated with `context="quiz"`; every save snapshots an immutable `FormVersion`; an attempt
    stores the member's answers encrypted (scoped PII) beside a PII-free verdict. A pass can satisfy an explicitly
    configured machine prerequisite. Machine access still requires the ordinary access checks.

    Switched by `membership.quizzes` (no module key of its own). It is a CORE app, never separable: attempts hold
    encrypted personal data that must stay readable, erasable and exportable.
    """
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.forms_quiz"
    verbose_name = "Tests and quizzes"
