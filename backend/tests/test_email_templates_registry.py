
import pytest
from django.core.exceptions import ValidationError
from django.template import Context, Template

from apps.integrations.email_templates_registry import (
    HARDWARE_REQUESTER_KEYS,
    HARDWARE_STAFF_KEYS,
    PRINTING_REQUESTER_KEYS,
    PRINTING_STAFF_KEYS,
    REGISTRY,
    all_send_keys,
    get_entry,
    iter_entries,
    validate_email_template_strings,
)
from apps.integrations.email_templates_registry_fablab import FABLAB_STREAM_KEYS
from apps.integrations.email_templates_registry_research import FAMILY_EVENTS, REQUESTER_EVENTS
from apps.integrations.models import EmailTemplate
from apps.makerspaces.models import Makerspace


def test_registry_declares_all_send_path_keys():
    expected = {
        *{("hardware", "requester", key) for key in HARDWARE_REQUESTER_KEYS},
        *{("hardware", "staff", key) for key in HARDWARE_STAFF_KEYS},
        *{("printing", "requester", key) for key in PRINTING_REQUESTER_KEYS},
        *{("printing", "staff", key) for key in PRINTING_STAFF_KEYS},
        ("devices", "staff", "offline"), ("devices", "staff", "recovered"),
        # FabLab lifecycle and reminder entries cover both audiences. Keep the
        # complete key-set assertion while accepting the intentionally merged families.
        *{
            (stream, audience, key)
            for stream, keys in FABLAB_STREAM_KEYS.items()
            for key in keys
            for audience in ("requester", "staff")
        },
    }

    expected |= {
        (stream, "staff", key)
        for stream, keys in FAMILY_EVENTS.items() for key in keys
    } | {
        (stream, "requester", key)
        for stream, keys in REQUESTER_EVENTS.items() for key in keys
    } | {("membership", audience, "broadcast") for audience in ("requester", "staff")}
    expected |= {("payments", "requester", "document_" + kind)
                 for kind in ("receipt", "credit_note", "bill")}
    # Stale since cd4d83ca (L4 erasure decisions) and 48a9dcf7 (L3 card notices), R3 AG1: both
    # deliberately register membership entries for both audiences.
    from apps.integrations.email_templates_registry_r2_l3 import TEXT as R2_L3_TEXT
    from apps.integrations.email_templates_registry_r2_l4 import TEXT as R2_L4_TEXT
    expected |= {("membership", audience, key) for key in (*R2_L3_TEXT, *R2_L4_TEXT)
                 for audience in ("requester", "staff")}
    # Device Adapter API (decisions 310-312): the adapter notices carry both a staff and a requester body.
    expected |= {("devices", "requester", "adapter_detection"), ("devices", "requester", "adapter_session_ending"),
                 ("devices", "staff", "adapter_access_denied"), ("devices", "staff", "adapter_attention"),
                 ("devices", "staff", "adapter_detection"), ("devices", "staff", "adapter_runout"),
                 # NCA audit 0.12.0: an adapter job report held for staff review.
                 ("devices", "staff", "adapter_job_review")}
    # Decisions 602/605/608: private money, authority, programme and outcome editors.
    from apps.integrations.notification_catalog_money import REIMBURSEMENT_KINDS, PAYOUT_KINDS, REVIEW_KINDS
    from apps.integrations.notification_catalog_programme_updates import PROGRAMME_UPDATES
    expected |= {("events", "requester", "reimb_" + event) for event in REIMBURSEMENT_KINDS}
    expected |= {("events", "staff", "reimb_" + event) for event in REVIEW_KINDS}
    expected |= {("payments", "requester", "payout_" + event) for event in PAYOUT_KINDS}
    expected.add(("payments", "staff", "payout_payee_review_required"))
    expected |= {("accounts", audience, event) for audience in ("staff", "requester") for event in (
        "staff_role_granted", "staff_role_changed", "staff_role_revoked", "access_restricted",
        "access_restored", "authority_changed")}
    expected |= {(stream, audience, event) for stream, events in (
        ("hardware", ("return_due_changed", "problem_report_triaged", "kiosk_replay_unmet_rules")),
        ("bookings", ("arrival_reversed", "issue_resolved")))
        for event in events for audience in ("requester", "staff")}
    expected |= {("events", "requester", event) for event in PROGRAMME_UPDATES}
    expected |= {("accounts", "staff", event) for event in (
        "delivery_attention_required", "fanout_dead", "evidence_cleanup_failed", "quota_warning")}
    assert len(REGISTRY) == len(expected)
    assert all_send_keys() == expected


def test_registry_default_templates_render_against_sample_context():
    for key, entry in iter_entries():
        context = Context(entry.sample_context, autoescape=True)
        Template(entry.default_subject).render(context).strip()
        Template(entry.default_text).render(context)
        if entry.default_html:
            Template(entry.default_html).render(context)

        assert get_entry(*key) is entry


def test_registry_spot_checks_current_default_shapes():
    printing_html = get_entry("printing", "requester", "submitted").default_html
    hardware_staff_text = get_entry("hardware", "staff", "submitted").default_text

    assert printing_html.startswith('{% extends "email/base.html" %}')
    assert "{{ staff_summary }}" in hardware_staff_text


def test_validator_rejects_unknown_registry_key():
    with pytest.raises(ValidationError):
        validate_email_template_strings(
            "hardware",
            "requester",
            "not_real",
            "Subject",
            "Text",
            "",
        )


def test_validator_rejects_invalid_template_syntax():
    with pytest.raises(ValidationError, match="Email template has invalid syntax"):
        validate_email_template_strings(
            "hardware",
            "requester",
            "request_received",
            "Subject",
            "{{ broken syntax %}",
            "",
        )


@pytest.mark.django_db
def test_email_template_full_clean_rejects_invalid_subject_syntax():
    makerspace = Makerspace.objects.create(name="Template Lab", slug="template-lab")
    template = EmailTemplate(
        makerspace=makerspace,
        stream=EmailTemplate.Stream.HARDWARE,
        audience=EmailTemplate.Audience.REQUESTER,
        key="request_received",
        subject="{{ broken syntax %}",
        text_body="Text",
    )

    with pytest.raises(ValidationError, match="Email template has invalid syntax"):
        template.full_clean()
