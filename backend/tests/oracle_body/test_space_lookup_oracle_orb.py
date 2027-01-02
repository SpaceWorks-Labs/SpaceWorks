"""ORACLE-BODY (decisions 733, 1235): a foreign object and a missing object answer byte-identically.

Each case: staff of a HOME space call the route with an id that exists only in a FOREIGN space and with an id that
exists nowhere. Status, code and body must be equal (Django's `get_object_or_404` text, "No X matches the given
query.", must not leak against a bare "Not found."). A home control proves the route works for its own space (1215).
"""
import pytest
from django.urls import reverse

from apps.boxes.models import QrCode
from tests.inventory.test_tracking_conversion_invflows import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
MISSING = 2_147_000_000


def same(a, b):
    assert (a.status_code, a.content) == (b.status_code, b.content), (a.status_code, a.content[:160], b.status_code, b.content[:160])
    assert a.status_code == 404, (a.status_code, a.content[:160])


def _qr(space, product):
    return QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)


@pytest.mark.parametrize("route,method", (("qr-print", "get"), ("qr-revoke", "post")))
def test_a_foreign_qr_answers_exactly_like_a_missing_qr_orb(route, method):
    home, _a, client, product = world(False, slug="orb-qr-home")
    foreign, _b, _c, fproduct = world(False, slug="orb-qr-foreign")
    mine, theirs = _qr(home, product), _qr(foreign, fproduct)
    call = getattr(client, method)
    same(call(reverse(route, args=[theirs.pk])), call(reverse(route, args=[MISSING])))
    assert call(reverse(route, args=[mine.pk])).status_code == 200


def test_the_event_insights_space_param_answers_a_foreign_space_like_a_missing_one_orb():
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_object_helpers import client_for
    home = live_space("orb-ins-home", MODULE_KEYS)
    foreign = live_space("orb-ins-foreign", MODULE_KEYS)
    client = client_for(staff_account(home, "orb-ins-mgr", "space_manager"), home, False)
    url = reverse("events-programme-admin-space-insights")
    same(client.get(url, {"makerspace": foreign.pk}), client.get(url, {"makerspace": MISSING}))
    assert client.get(url, {"makerspace": home.pk}).status_code == 200


def test_analytics_summary_answers_a_foreign_space_like_a_missing_one_orb():
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_object_helpers import client_for
    home = live_space("orb-an-home", MODULE_KEYS)
    foreign = live_space("orb-an-foreign", MODULE_KEYS)
    client = client_for(staff_account(home, "orb-an-mgr", "space_manager"), home, False)
    name = "admin-makerspace-analytics"
    same(client.get(reverse(name, args=[foreign.pk])), client.get(reverse(name, args=[MISSING])))


@pytest.mark.parametrize("module,call", (("apps.boxes.access", "qr"), ("apps.events.programme.views_insights", "insights")))
def test_the_stock_lookup_is_the_stubbed_twin_that_tells_a_foreign_id_from_a_missing_one_orb(monkeypatch, module, call):
    import importlib

    from django.shortcuts import get_object_or_404
    monkeypatch.setattr(importlib.import_module(module), "get_or_bare_404", get_object_or_404)
    # decision 1236: the handler now rewrites the stock text too; switch that layer off so the twin still proves the lookup swap
    monkeypatch.setattr("apps.hardware_requests.exceptions.bare_lookup_miss", lambda response: response)
    if call == "qr":
        home, _a, client, _p = world(False, slug="orb-twin-qr-home")
        foreign, _b, _c, fproduct = world(False, slug="orb-twin-qr-foreign")
        theirs = _qr(foreign, fproduct)
        real = client.get(reverse("qr-print", args=[theirs.pk]))
        gone = client.get(reverse("qr-print", args=[MISSING]))
    else:
        from tests.fixed_roles.helpers import staff_account
        from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
        from tests.modules.switch_matrix_object_helpers import client_for
        home, foreign = live_space("orb-twin-ins-home", MODULE_KEYS), live_space("orb-twin-ins-foreign", MODULE_KEYS)
        client = client_for(staff_account(home, "orb-twin-ins-mgr", "space_manager"), home, False)
        url = reverse("events-programme-admin-space-insights")
        real, gone = client.get(url, {"makerspace": foreign.pk}), client.get(url, {"makerspace": MISSING})
    assert real.status_code == gone.status_code == 404
    assert real.content != gone.content
