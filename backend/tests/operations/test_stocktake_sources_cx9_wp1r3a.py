"""Stocktake source registry census and manual discipline's conditional policy."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.capabilities import FEATURES
from apps.operations.models import StocktakePolicy, StocktakeSession
from apps.operations.reminder_registry import registered_sources
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.census_support_cx9_wp1r3a import audit_delta
from tests.operations.route_support_cx11b_g4 import send, snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]


def test_every_registered_stocktake_reminder_source_has_the_real_off_on_replay_proof():
    sources = {source.key: source for source in registered_sources() if source.module == "stocktake"}
    assert set(sources) == {"stocktake.scheduled"}
    source = sources["stocktake.scheduled"]
    assert (source.feature, source.requires_notifications) == ("stocktake.discipline", False)
    from tests.operations import test_discipline_switch_cx11b_p1 as proofs
    function = proofs.test_stocktake_worker_off_keeps_policy_and_on_creates_one_blind_session
    keys = next(mark.args[1] for mark in function.pytestmark if mark.name == "parametrize" and mark.args[0] == "key")
    assert set(keys) == {source.module, source.feature}
    assert {key for key, feature in FEATURES.items() if feature.parent_module == "stocktake"} == {source.feature}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_manual_creation_census_covers_every_blind_input_with_discipline_off_on(native):
    space, client, _ = object_world(native)
    StocktakePolicy.objects.create(makerspace=space, blind_default=True, variance_threshold=3)
    for disabled in (False, True):
        for blind in (None, False, True):
            with rolled_back():
                if disabled:
                    switch(space, "stocktake.discipline")
                body = {} if blind is None else {"blind": blind}
                url = reverse("stocktakes", args=[space.pk])
                before, audits = snapshot(), AuditLog.objects.count()
                if disabled and blind is True:
                    with no_domain_writes():
                        response = send(client, "POST", url, body)
                    assert response.status_code == 400
                    assert response.data == {"blind": "Stocktake discipline is disabled."}
                    assert snapshot() == before
                else:
                    response = send(client, "POST", url, body)
                    assert response_pair(response) == (201, None)
                    saved = StocktakeSession.objects.get(pk=response.data["id"])
                    assert (saved.blind, saved.variance_threshold) == (
                        False if disabled else True if blind is None else blind, None if disabled else 3)
                    assert audit_delta(audits) == ["stocktake.created"]
                    assert StocktakePolicy.objects.get(makerspace=space).blind_default is True
            space.refresh_from_db()
