"""backend-B01 F1: a minor without current guardian consent is never on the open web (no database)."""
from types import SimpleNamespace

import pytest

from apps.accounts.staff_identity import PERSON_KIND
from apps.makerspaces import account_profile_minors
from apps.makerspaces.public_profile_access import account_is_open_web


def _user():
    return SimpleNamespace(pk=7, account_kind=PERSON_KIND, retired_at=None, merged_into_id=None,
                           is_active=True, access_status="active", is_tenant_dump_stub=False)


def _profile(recorded_minor):
    return SimpleNamespace(is_visible=True, public_visible=True, public_consented_at=object(),
                           recorded_minor=recorded_minor)


@pytest.mark.parametrize(("recorded", "consented", "expected"),
                         [(False, False, True), (True, True, True), (True, False, False)])
def test_open_web_needs_guardian_consent_for_a_minor(monkeypatch, recorded, consented, expected):
    monkeypatch.setattr(account_profile_minors, "guardian_consented", lambda user: consented)
    assert account_is_open_web(_user(), has_handle=True, account=_profile(recorded)) is expected


def test_the_presence_tv_opt_out_keeps_its_own_rule(monkeypatch):
    monkeypatch.setattr(account_profile_minors, "guardian_consented", lambda user: False)
    assert account_is_open_web(_user(), has_handle=True, account=_profile(True), minors_need_guardian=False) is True
