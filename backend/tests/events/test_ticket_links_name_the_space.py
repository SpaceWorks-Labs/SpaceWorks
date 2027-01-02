"""journeys-leads-2 F2: a mailed ticket link carries its space, so no link behind it is dead. No database."""
from types import SimpleNamespace as NS

import pytest

from apps.events.orders_attendees import claim_url
from apps.events.transfers import accept_url


@pytest.mark.parametrize("build, page", [(claim_url, "ticket-claims"), (accept_url, "ticket-transfers")])
def test_mailed_ticket_links_name_the_space(build, page, settings):
    settings.PUBLIC_APP_BASE_URL = "https://hub.example/"
    space = NS(slug="lab", frontend_domain="", frontend_domain_status="")
    assert build("tok", space) == f"https://hub.example/m/lab/member/{page}/tok"
    own = NS(slug="lab", frontend_domain="lab.example", frontend_domain_status="verified")
    assert build("tok", own) == f"https://lab.example/member/{page}/tok"
