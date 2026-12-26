"""persona-fx-setup F11 (decision 2151): an imprint for every space, and a privacy notice that names who answers."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.operations import legal_pages
from apps.operations.legal_defaults import imprint_default, privacy_default


def space(location="1 Main Road\nKochi", email="help@lab.test", name="Tinker *Lab*"):
    return SimpleNamespace(name=name, location=location, branding_config={"support_email": email})


def test_the_default_privacy_notice_names_the_space_and_its_address():
    text = privacy_default(space())
    assert "help@lab.test" in text and "Tinker \\*Lab\\* is responsible" in text
    assert "is responsible for your information here" in privacy_default(space(email=""))
    assert "Ask the space you use" in privacy_default()


def test_the_imprint_shows_what_the_space_entered_and_nothing_when_it_entered_nothing():
    assert imprint_default(space()) == "# Imprint\n\n**Tinker \\*Lab\\***\n\n1 Main Road Kochi\n\nhelp@lab.test"
    assert imprint_default(space(location="", email="")) == "" and imprint_default() == ""


def test_the_footer_link_needs_something_to_show(monkeypatch):
    monkeypatch.setattr(legal_pages, "space_override", lambda makerspace, slug: "")
    monkeypatch.setattr(legal_pages, "_platform_row", lambda slug, language: None)
    assert legal_pages.imprint_shown(space(email="")) and not legal_pages.imprint_shown(space(location="", email=""))


def _operator(monkeypatch, *, several):
    row = SimpleNamespace(markdown="# Host GmbH\n\n2 Side Street", language="", updated_at=None)
    monkeypatch.setattr(legal_pages, "space_override", lambda makerspace, slug: "")
    monkeypatch.setattr(legal_pages, "_platform_row", lambda slug, language: row)
    monkeypatch.setattr(legal_pages, "_shares_installation", lambda makerspace: several)


def test_a_space_that_shares_an_installation_is_named_above_the_operator(monkeypatch):
    _operator(monkeypatch, several=True)
    page = legal_pages.resolve("imprint", makerspace=space())
    assert page["source"] == "platform"
    assert page["markdown"] == (imprint_default(space()) + "\n\n## Operator of this installation\n\n"
                                "### Host GmbH\n\n2 Side Street")


def test_the_operator_stands_alone_where_there_is_no_space_to_name(monkeypatch):
    _operator(monkeypatch, several=True)
    alone = "# Host GmbH\n\n2 Side Street"
    assert legal_pages.resolve("imprint")["markdown"] == alone
    assert legal_pages.resolve("imprint", makerspace=space(location="", email=""))["markdown"] == alone
    assert legal_pages.resolve("terms", makerspace=space())["markdown"] == alone
    _operator(monkeypatch, several=False)
    assert legal_pages.resolve("imprint", makerspace=space())["markdown"] == alone


@pytest.mark.django_db
def test_space_then_operator_then_the_spaces_own_details():
    from tests.audit_explorer_helpers import superadmin
    from tests.return_helpers import authenticated_client, make_space
    row = make_space("imprint-lab")
    row.location = "1 Main Road"
    row.save(update_fields=["location"])
    url = f"/api/v1/discover/legal/imprint/?space={row.slug}"
    assert "1 Main Road" in APIClient().get(url).json()["markdown"]
    client = authenticated_client(superadmin("imprint-root"))
    put = client.put("/api/v1/admin/platform/legal-pages/imprint", {"markdown": "# Operator"}, format="json")
    assert put.status_code == 200
    assert APIClient().get(url).json()["source"] == "platform"
    assert "1 Main Road" not in APIClient().get(url).json()["markdown"]
    make_space("imprint-neighbour")
    both = APIClient().get(url).json()["markdown"]
    assert both.index("1 Main Road") < both.index("Operator of this installation") < both.index("### Operator")
    row.branding_config = {**row.branding_config, "legal_pages": {"imprint": {"markdown": "# Ours", "updated_at": None}}}
    row.enabled_features = sorted({*row.enabled_features, "legal.space_pages"})
    row.save(update_fields=["branding_config", "enabled_features"])
    assert APIClient().get(url).json()["markdown"] == "# Ours"
