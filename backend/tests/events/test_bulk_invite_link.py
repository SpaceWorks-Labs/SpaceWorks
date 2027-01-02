"""B03 F2: an event invitation links to the space's verified domain, never an unverified one."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.events import invites, services_bulk_invites as bulk
from apps.makerspaces.models import Makerspace


def _prepared_body(monkeypatch, settings, status):
    settings.PUBLIC_APP_BASE_URL = "https://platform.example"
    space = Makerspace(slug="lab", frontend_domain="events.lab.example", frontend_domain_status=status)
    event = SimpleNamespace(makerspace=space, title="Talk", public_token="tok123", is_public=True,
                            page_state=bulk.Event.PageState.LIVE, status=bulk.Event.Status.PUBLISHED,
                            ends_at=timezone.now() + timedelta(days=1),
                            registration_cutoff_at=None, registration_cutoff_lead_minutes=None)
    invite = SimpleNamespace(event=event, makerspace_id=1, revoked_at=None, uses=0, max_uses=1, expires_at=None,
                             email_digest=bulk.code_digest("guest@example.org", "email"))
    event.makerspace_id = 1
    rows = SimpleNamespace(select_related=lambda *a: rows, filter=lambda *a, **k: rows, first=lambda: invite)
    monkeypatch.setattr(bulk, "EventInvite", SimpleNamespace(objects=rows))
    monkeypatch.setattr(bulk, "User", SimpleNamespace(objects=SimpleNamespace(
        filter=lambda **k: SimpleNamespace(first=lambda: None))))
    monkeypatch.setattr(bulk.event_authority, "require", lambda *a: None)
    monkeypatch.setattr(invites, "require_feature", lambda *a: None)
    sent = {}
    monkeypatch.setattr(bulk, "render", lambda log, **content: sent.update(content))
    log = SimpleNamespace(source_id=1, makerspace_id=1, to_email="guest@example.org", source_metadata={})
    assert bulk.prepare_invitation(log) is True
    return sent["text_body"]


@pytest.mark.parametrize("status,link", [
    (Makerspace.DomainStatus.VERIFIED, "https://events.lab.example/e/tok123"),
    (Makerspace.DomainStatus.PENDING, "https://platform.example/e/tok123"),
])
def test_invitation_link_host(monkeypatch, settings, status, link):
    assert _prepared_body(monkeypatch, settings, status).endswith("\n" + link)
