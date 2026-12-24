"""CX9 C6 cell 236 (email): mandatory mail, uncertain outcomes, log state and recovery side effects.

* Mandatory mail (drift-guarded): the exact set of (stream, event) pairs no switch or opt-out may
  disable is pinned (``EMAIL_MODULE_EXEMPT`` + ``ALWAYS_ON`` + hardware closed_with_issue). For each,
  ``mandatory_email`` is true and a person's stored email opt-out for that feature does not turn it off.
* Log models (drift-guarded): every delivery/send log model is classified; their state columns
  (status/attempts) are decided workflow state, while a SENT row is terminal (cited).
* An uncertain SMTP/provider acceptance is never released or auto-resent by age, retry or operator
  (decision 515's documented exception kept); recovery re-emits explicitly at most once and never
  changes the business row or its audit; account proof mail is sent with email off: cited proofs.
"""
import pytest

from apps.integrations.dispatch_policy import EMAIL_MODULE_EXEMPT
from apps.integrations.notification_rules import ALWAYS_ON
from apps.notifications.preferences import mandatory_email, personal_enabled
from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = [pytest.mark.area_email]
MANDATORY = {
    ("account", "password_reset"), ("account", "email_verification"), ("hardware", "return_reminder"),
    ("account", "security_login_new_device"), ("account", "security_password_changed"),
    ("account", "security_mfa_changed"), ("account", "security_account_locked"), ("account", "security_login_code"),
    ("account", "security_email_change"), ("account", "security_email_changed"),
    ("account", "security_email_notice"),
    ("hardware", "closed_with_issue"),
}
LOG_MODELS = {
    "EmailLog": "Workflow state (pending -> sent/failed); a sent row is terminal and never re-sent.",
    "NotificationDeliveryLog": "Per-channel attempt state for one delivery; terminal states are final.",
    "SmsSendLog": "Provider send telemetry for OTP/SMS budgets; append per send.",
    "PushDeliveryAttempt": "One row per push attempt; provider outcome recorded once.",
}
CITED = (
    ("tests/cloud/email/test_integration_reconciliation.py::test_new_attempt_number_cannot_evade_unknown_acceptance", ()),
    ("tests/cloud/email/test_integration_reconciliation.py::test_no_age_or_operator_override_can_release_uncertainty", ()),
    ("tests/cloud/email/test_integration_reconciliation.py::test_accepted_crash_recovery_survives_attempt_increment", ()),
    ("tests/cloud/email/test_budget.py::test_accepted_uncertain_and_active_reservations_share_one_cap", ()),
    ("tests/integrations/test_cross_audit_mail_recovery_cx9_wp6.py::test_ordinary_disabled_mail_replay_is_terminal_but_fresh_restored_mail_sends", ()),
    ("tests/integrations/test_cross_audit_mail_recovery_cx9_wp6.py::test_account_proof_is_sent_with_email_off_and_its_secret_is_never_persisted", ()),
    ("tests/test_email_log.py::test_dispatch_email_creates_sent_log_row", ()),
    ("tests/messaging/test_consent_m1h.py::test_consent_is_immutable_at_model_and_database", ()),
)


def test_the_mandatory_mail_set_is_exactly_the_reviewed_set():
    live = set(EMAIL_MODULE_EXEMPT) | {("hardware", event) for event in ALWAYS_ON} | {("hardware", "closed_with_issue")}
    assert live == MANDATORY, "Adding or removing mandatory mail changes who can never opt out: review it"
    assert all(mandatory_email(stream, event) for stream, event in MANDATORY)
    assert not mandatory_email("account", "newsletter") and not mandatory_email("hardware", "accepted")


@pytest.mark.django_db
@pytest.mark.parametrize("stream,event", sorted(MANDATORY))
def test_a_stored_personal_opt_out_cannot_silence_mandatory_mail(stream, event):
    from apps.notifications.models import MemberNotificationPreference
    from tests.return_helpers import make_space, make_user
    space = make_space(f"recon-mandatory-{stream}-{event}".replace("_", "-")[:50])
    person = make_user(f"recon-mandatory-{event}"[:30])
    feature = {"hardware": "hardware_requests", "account": "account"}[stream]
    MemberNotificationPreference.objects.create(makerspace=space, user=person, feature=feature,
                                                channel="email", enabled=False)
    assert personal_enabled(space, person.pk, feature, "email", stream=stream, event=event) is True
    assert personal_enabled(space, person.pk, feature, "email", stream=stream, event="not_mandatory") is False


def test_every_send_log_model_is_classified_and_mail_rules_are_cited():
    from django.apps import apps
    names = {model.__name__ for label in ("integrations", "notifications")
             for model in apps.get_app_config(label).get_models()
             if model.__name__.endswith(("Log", "Attempt")) and "Generation" not in model.__name__}
    assert names == set(LOG_MODELS), "A new delivery log model must be classified"
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)
