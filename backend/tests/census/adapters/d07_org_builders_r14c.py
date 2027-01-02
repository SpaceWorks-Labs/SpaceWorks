"""Request builders for the lane C organization routes (`test_org_matrix_census_D07.BUILDERS` entry shape).

`(class path, verb) -> (organization state, success status, body factory(world), path bindings factory(world))`.
"""
HOSTING = "apps.hosting_requests.views_staff."
SENDER = "apps.integrations.org_sender_views.OrganizationEmailSenderView"


def hosting_invitation(world):
    """One live organization invitation of the `main` organization, written by the production row writer (cached on the world)."""
    cached = getattr(world, "d07c_invitation", None)
    if cached is not None:
        return cached
    from datetime import timedelta
    from django.utils import timezone
    from apps.hosting_requests import applicant, tokens
    from apps.hosting_requests.models import HostingRequest
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters import d07_org_kind as kind
    _raw, digest = tokens.mint()
    with boundary_tenant_write(world.home.pk):
        row = applicant.invitation_row(
            kind=HostingRequest.InviterKind.ORGANIZATION, makerspace=None, organization=world.orgs["main"],
            actor=world.actors[kind.GOV_ALL], invitee_email="d07-cancel@example.test", space_name="", note="",
            invite_token_digest=digest, invite_expires_at=timezone.now() + timedelta(days=7))
        row.status = HostingRequest.Status.INVITED
        row.save()
    world.d07c_invitation = row
    return row


R14C_BUILDERS = {
    (SENDER, "GET"): ("main", 200, None, None),
    (SENDER, "PUT"): ("main", 200, lambda w: {"sender_name": "D07 census", "reply_to": "d07@example.test"}, None),
    (HOSTING + "OrganizationHostingInvitationsView", "GET"): ("main", 200, None, None),
    (HOSTING + "OrganizationHostingInvitationsView", "POST"): (
        "main", 201, lambda w: {"invitee_email": "d07-invitee@example.test", "space_name": "D07", "note": ""}, None),
    (HOSTING + "OrganizationHostingInvitationCancelView", "POST"): (
        "main", 200, None, lambda w: {"pk": w.orgs["main"].pk, "invitation_id": hosting_invitation(w).pk}),
}


def enable_hosting(settings, monkeypatch):
    """`hosting_requests.availability.require_public_available` answers 404 unless hosting is on, mail works and the base URL is
    set; none of that is a role verdict (the same switches `tests/hosting_requests/conftest.py` sets)."""
    settings.PUBLIC_SPACE_REQUESTS_ENABLED = True
    settings.PUBLIC_APP_BASE_URL = "https://d07-census.example.test"
    monkeypatch.setattr("apps.hosting_requests.availability.email_enabled", lambda: True)
