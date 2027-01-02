"""Staff see the notice on every read of a saved form that asks for an age this server cannot collect."""
from types import SimpleNamespace

from apps.events.contributions import projections
from apps.events.hackathons import admission_config
from apps.events.programme import forms

AGED = {"schema_version": 2, "questions": [{"id": "age", "type": "age_at_event"}]}


def test_the_programme_editor_the_application_settings_and_the_posting_carry_it(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    for name, value in (("selector_for", {}), ("resolve_form", None), ("event_version", 1)):
        monkeypatch.setattr(forms, name, lambda *a, value=value, **k: value)
    event = SimpleNamespace(pk=1, custom_form=AGED)
    row = SimpleNamespace(form_schema=AGED, **{key: None for key in (
        "briefing", "skills", "visibility", "approval_required", "opens_at", "closes_at",
        "requirements", "permission_preset")})
    monkeypatch.setattr(projections, "posting", lambda item, **_more: {})
    monkeypatch.setattr("django.forms.models.model_to_dict", lambda *a, **k: {})
    monkeypatch.setattr(admission_config, "occupancy", lambda *a: {})
    monkeypatch.setattr(admission_config.HackathonCocRevision, "objects",
                        SimpleNamespace(filter=lambda **k: SimpleNamespace(first=lambda: None)))
    config = SimpleNamespace(pk=1, event=event, event_id=1, version=1, enabled=True, coc_revision=0,
                             application_form=AGED)

    def reads():
        return (forms.project_form(event, actor=None, key="registration"),
                admission_config.project(config), projections.admin_posting(row))

    assert all("without the age question" in read["form_notice"] for read in reads())
    settings.PII_ENCRYPTION_ENABLED = True
    assert [read["form_notice"] for read in reads()] == [None, None, None]
