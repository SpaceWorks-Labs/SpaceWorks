"""The renewal reminder leads to the page where the member can cancel (persona-fx-membership-r2 F2). No database."""
from types import SimpleNamespace

import pytest

from apps.integrations import email_templates, reminder_wording
from apps.integrations.email_templates_registry_research import build_entries
from apps.integrations.notification_links import external_links
from apps.makerspaces import notifications_p2_terms as terms

PAGE = "/m/forge/member/account?section=membership"


def _space():
    return SimpleNamespace(pk=3, name="Forge", slug="forge", frontend_domain="", frontend_domain_status="none")


@pytest.mark.parametrize("event", ["renewal_due", "grace_started"])
def test_the_reminder_links_the_membership_page_and_says_how_to_cancel(monkeypatch, settings, event):
    settings.PUBLIC_APP_BASE_URL = "https://spaces.example"
    monkeypatch.setattr(email_templates, "render", lambda *_args, **_more: {"subject": "S", "text_body": "T", "html_body": ""})
    term = SimpleNamespace(membership_id=5, status="active", membership=SimpleNamespace(makerspace=_space()))
    content = terms.term_body(term, event)
    assert content["link"] == PAGE
    assert external_links(_space(), content)["text"].endswith(f"https://spaces.example{PAGE}")
    assert "cancel it, open Account, then Membership" in build_entries()[("membership", "requester", event)].default_text


def test_a_space_s_own_wording_gets_the_same_link(monkeypatch, settings):
    from apps.makerspaces import local_time
    settings.PUBLIC_APP_BASE_URL = "https://spaces.example"
    monkeypatch.setattr(terms, "load", lambda _envelope: SimpleNamespace(plan=SimpleNamespace(name="Basic"), ends_at=None))
    monkeypatch.setattr(local_time, "to_local", lambda _space, _at: SimpleNamespace(
        date=lambda: SimpleNamespace(isoformat=lambda: "2026-12-31")))
    user = SimpleNamespace(display_name="Ada", first_name="")
    values = reminder_wording.subject_values(_space(), user, "membership.term", "renewal_due", "9")
    assert values["link"] == f"https://spaces.example{PAGE}"
