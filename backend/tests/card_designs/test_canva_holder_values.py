"""Card Studio (lane L1): the holder `values` endpoint that lets the live canvas preview a real member on every field.

Covers the 200 shape, the sensitive opt-in tags never being returned (per tag), the 404 for a holder outside the design's
space/programme/event, the 403 without the design's action, a superadmin with no PII window, and the OpenAPI entry.
"""
import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.card_designs import data_fields, resolution
from apps.card_designs.holders import spec_for
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.l3_local.helpers import card_space, client, issue, manager, member

pytestmark = pytest.mark.django_db


def _url(design, holder_id):
    return f"/api/v1/admin/card-designs/{design.pk}/holders/{holder_id}"


def _world(slug):
    space = card_space(slug)
    sm = manager(space)
    _user, membership = member(space)
    card = issue(space, membership, sm)
    design, _ = resolution.get_or_create(space, "member_cards", actor=sm)
    return space, sm, card, design


def test_values_for_a_live_holder_carry_every_printable_tag_and_no_sensitive_one():
    _space, sm, card, design = _world("cv-ok")
    response = client(sm).get(_url(design, card.pk))
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == card.pk and body["kind"] == "member_card"
    assert body["name"] and body["values"]["name"] == body["name"]
    assert body["values"]["number"] == body["number"]
    assert {"space", "issued_on", "plan", "valid_until", "member_since", "role"} <= set(body["values"])
    assert all(isinstance(value, str) for value in body["values"].values())
    for tag in data_fields.SENSITIVE_TAGS:
        assert tag not in body["values"]


@pytest.mark.parametrize("tag", data_fields.SENSITIVE_TAGS)
def test_a_sensitive_tag_in_the_snapshot_is_still_never_returned(tag, monkeypatch):
    _space, sm, card, design = _world(f"cv-sens-{tag.replace('_', '-')}")
    import dataclasses
    from apps.card_designs import holder_samples
    spec = spec_for("member_card")
    real = spec.snapshot
    leaky = dataclasses.replace(spec, snapshot=lambda c: {**real(c), tag: "O+ secret"})
    monkeypatch.setattr(holder_samples, "spec_for", lambda kind: leaky)
    body = client(sm).get(_url(design, card.pk)).json()
    assert tag not in body["values"] and "secret" not in str(body)


def test_a_holder_of_another_space_is_404_and_so_is_an_unknown_id():
    _space, sm, _card, design = _world("cv-scope-a")
    other = card_space("cv-scope-b")
    stranger = issue(other, member(other, "x")[1], manager(other, "osm"))
    api = client(sm)
    assert api.get(_url(design, stranger.pk)).status_code == 404
    assert api.get(_url(design, 999999)).status_code == 404


def test_a_revoked_card_is_not_previewable():
    from django.utils import timezone
    _space, sm, card, design = _world("cv-revoked")
    type(card).objects.filter(pk=card.pk).update(revoked_at=timezone.now())
    assert client(sm).get(_url(design, card.pk)).status_code == 404


def test_without_the_design_action_it_is_refused():
    space, _sm, card, design = _world("cv-403")
    outsider = member(space, "plain")[0]
    assert client(outsider).get(_url(design, card.pk)).status_code in (403, 404)
    assert APIClient().get(_url(design, card.pk)).status_code in (401, 403)


def test_staff_of_another_space_does_not_see_the_design_at_all():
    _space, _sm, card, design = _world("cv-xspace")
    other_manager = manager(card_space("cv-xspace-b"), "intruder")
    assert client(other_manager).get(_url(design, card.pk)).status_code in (403, 404)


def test_a_superadmin_without_a_pii_window_is_refused():
    _space, _sm, card, design = _world("cv-root")
    root = User.objects.create_user(username="cv-root-admin", password="Root password 77!", account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    api = APIClient()
    force_recent_authenticate(api, root)
    response = api.get(_url(design, card.pk))
    assert response.status_code in (403, 404)
    assert "secret" not in response.content.decode()


def test_the_route_is_in_the_openapi_schema():
    from drf_spectacular.generators import SchemaGenerator
    paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
    entry = paths["/api/v1/admin/card-designs/{id}/holders/{holder_id}"]["get"]
    assert {"200", "401", "403", "404"} <= set(entry["responses"])
