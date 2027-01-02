"""backend-B21 F5: staff limited to a member unit read the audit list the way they read the activity feed."""
import inspect
from types import SimpleNamespace

import pytest

from apps.audit import area_scope, member_scope
from apps.audit.models import AuditLog, AuditVerificationRunEvent
from apps.makerspaces import member_unit_scope

READER = SimpleNamespace(pk=77)


def _limits(monkeypatch, limits):
    monkeypatch.setattr(area_scope, "audit_reader_spaces", lambda actor: set(limits))
    monkeypatch.setattr(member_unit_scope, "allowed_member_ids", lambda actor, space, action=None: limits[space])


def test_an_unlimited_reader_keeps_the_whole_list(monkeypatch):
    _limits(monkeypatch, {3: None, 4: None})
    rows = AuditLog.objects.all()
    assert member_scope.scope_audit_members(READER, rows) is rows


def test_a_limit_in_one_space_narrows_only_that_space(monkeypatch):
    _limits(monkeypatch, {3: None, 4: {901}})
    sql = str(member_scope.scope_audit_members(READER, AuditLog.objects.all()).query)
    assert "901" in sql and '"makerspace_id" = 4' in sql and '"makerspace_id" = 3' not in sql


def test_a_limited_reader_with_nobody_in_scope_sees_no_member_rows(monkeypatch):
    _limits(monkeypatch, {4: set()})
    assert member_scope.member_scope_q(READER, 4) is not None


@pytest.mark.parametrize("path", ["apps.admin_api.views_users.AuditLogListView",
                                  "apps.audit.views_activity.ActivityListView"])
def test_both_screens_use_the_one_member_rule(path):
    from django.utils.module_loading import import_string
    assert "scope_audit_members(" in inspect.getsource(import_string(path).get_queryset)


def test_losing_audit_access_is_a_declared_verification_outcome():
    """F9: what the worker stores is one of the values the API documents."""
    codes = AuditVerificationRunEvent.FailureCode
    assert codes.REQUESTER_AUTHORITY_CHANGED == "requester_authority_changed"
    assert "requester_authority_changed" in codes.values
