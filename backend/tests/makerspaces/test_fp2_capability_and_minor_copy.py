from types import SimpleNamespace

import pytest
from django.core.exceptions import ValidationError

from apps.makerspaces import capability_purge, capability_validation, minors_guard, module_install
from apps.makerspaces.community_policy import CommunityError


def translated(message):
    return f"translated: {message}"


def test_install_refusal_translates_human_text_with_a_module_argument(monkeypatch):
    monkeypatch.setattr(module_install, "gettext", translated)
    with pytest.raises(module_install.ModuleInstallError) as refusal:
        module_install.install_module(None, "not-a-module")
    assert str(refusal.value) == "translated: Unknown module 'not-a-module'."


def test_capability_validation_translates_messages_and_keeps_dependency_keys(monkeypatch):
    monkeypatch.setattr(capability_validation, "gettext", translated)
    with pytest.raises(ValidationError) as refusal:
        capability_validation.validate_capabilities([], ["membership.quizzes"])
    assert refusal.value.message_dict == {
        "enabled_features": ["translated: membership.quizzes requires membership to be enabled."],
    }


def test_purge_plan_summary_is_translated_at_display_time(monkeypatch):
    from apps.makerspaces.capability_purge_plans import BY_KEY

    plan = BY_KEY["machines.warranty"]
    summary = "Warranty records and documents on machines. Asset warranties stay."
    assert plan.summary == summary

    example = SimpleNamespace(key=plan.key, summary=plan.summary, preview=lambda _: {"warranties": 2})
    monkeypatch.setattr(capability_purge, "PLANS", [example])
    monkeypatch.setattr(capability_purge, "display", translated)
    assert capability_purge.purgeable_capabilities(SimpleNamespace(enabled_features=[])) == [{
        "key": "machines.warranty", "summary": translated(summary), "switched_on": False, "counts": {"warranties": 2},
    }]


def test_minor_refusal_preserves_its_code_and_status_while_translating_detail(monkeypatch):
    monkeypatch.setattr(minors_guard, "gettext", translated)
    monkeypatch.setattr(minors_guard, "minors_on", lambda _: True)
    monkeypatch.setattr(minors_guard, "profile_for", lambda *_: object())
    monkeypatch.setattr(minors_guard, "policy_for", lambda _: SimpleNamespace(minors_admitted=False))
    monkeypatch.setattr(minors_guard, "is_minor", lambda *_: True)
    with pytest.raises(CommunityError) as refusal:
        minors_guard.require_minor_clearance(object(), object(), "membership")
    assert refusal.value.status_code == 403 and refusal.value.detail == {
        "code": "minor_not_admitted",
        "detail": "translated: This space does not admit people under the age of majority.",
    }
