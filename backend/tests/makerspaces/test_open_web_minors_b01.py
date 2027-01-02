"""backend-B01 F1: a minor without current guardian consent is never on the open web (no database)."""
from types import SimpleNamespace

import pytest

from apps.accounts.staff_identity import PERSON_KIND
from apps.makerspaces import account_profile_minors, public_profile_access
from apps.presence import display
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


@pytest.mark.parametrize(("consented", "title"), [(False, None), (True, "Rover")])
def test_the_presence_tv_shows_a_minors_project_only_with_consent(monkeypatch, consented, title):
    monkeypatch.setattr(account_profile_minors, "guardian_consented", lambda user: consented)
    monkeypatch.setattr(account_profile_minors, "open_web_profiles",
                        lambda: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: _profile(True))))
    monkeypatch.setattr(public_profile_access, "PublicHandle",
                        SimpleNamespace(objects=SimpleNamespace(filter=lambda **kw: SimpleNamespace(exists=lambda: True))))
    project = SimpleNamespace(public_visible=True, title="Rover",
                              profile=SimpleNamespace(show_projects=True, user_id=7))
    row = SimpleNamespace(account_project=project, status="working", account_id=7, account=_user())
    assert display._project_title(row, None) == title
