from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.accounts import rbac
from apps.admin_api import views_email_logs
from apps.analytics import services
from apps.operations import reports_membership_growth, reports_retention


@pytest.mark.parametrize("previously_set", [False, True])
def test_clearing_analytics_secret_persists_and_audits_only_a_change(monkeypatch, previously_set):
    scope = SimpleNamespace(platform=True, label="platform", makerspace=None)
    row = SimpleNamespace(embed_secret="stored" if previously_set else "", save=Mock())
    audit = Mock()
    monkeypatch.setattr(services.transaction, "atomic", nullcontext)
    monkeypatch.setattr(services, "_row", lambda *args, **kwargs: row)
    monkeypatch.setattr(services, "describe", lambda *args: {"embed_secret_set": bool(row.embed_secret)})
    monkeypatch.setattr(services, "record", audit)

    assert services.update(scope, object(), {"embed_secret": " "}) == {"embed_secret_set": False}

    assert row.save.call_count == audit.call_count == int(previously_set)
    if previously_set:
        assert audit.call_args.args[1] == "analytics.connection_updated"
        assert audit.call_args.kwargs["meta"]["fields"] == ["embed_secret"]


def test_invalid_email_status_is_translated_without_changing_response_shape(monkeypatch):
    monkeypatch.setattr(views_email_logs, "has_staff_standing", lambda *args: True)
    monkeypatch.setattr(views_email_logs, "require_action", lambda *args: None)
    monkeypatch.setattr(views_email_logs, "get_object_or_404", lambda *args, **kwargs: SimpleNamespace(pk=1))
    monkeypatch.setattr(views_email_logs, "require_space_wide", lambda *args: None)
    monkeypatch.setattr(views_email_logs.rbac, "scope_by_action", lambda *args, **_more: Mock())
    translated = Mock(return_value="Translated refusal")
    monkeypatch.setattr(views_email_logs, "gettext", translated)
    request = SimpleNamespace(user=object(), query_params={"status": "unrecognized"})

    response = views_email_logs.EmailLogListView().get(request, 1)

    assert response.status_code == 400
    assert response.data == {"status": "Translated refusal"}
    translated.assert_called_once_with("Unknown status.")


@pytest.mark.parametrize(("enabled", "action"), [(False, rbac.Action.VIEW_AUDIT), (True, rbac.Action.MANAGE_MEMBERS)])
def test_growth_and_retention_choose_the_same_membership_history_action(settings, monkeypatch, enabled, action):
    if enabled:
        settings.MEMBERSHIP_HISTORY_REPORTS_USE_MANAGE_MEMBERS = True
    growth_scope = Mock(return_value=[])
    retention_scope = Mock(return_value=[])
    monkeypatch.setattr(reports_membership_growth, "scoped_spaces", growth_scope)
    monkeypatch.setattr(reports_retention, "scoped_spaces", retention_scope)

    assert reports_membership_growth.build_membership_growth(12).records == []
    assert reports_retention.build_member_retention(12).records == []
    growth_scope.assert_called_once_with(12, action, actor=None, modules=("membership",))
    retention_scope.assert_called_once_with(12, action, actor=None, modules=("membership",))
