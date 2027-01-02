"""Event HTTP fixtures use Django's test host as a recognized platform host."""

import pytest


@pytest.fixture(autouse=True)
def event_test_host(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}


# Decision 2144: no autouse rail. A test that needs seat holds opts in with `events_rail` (a real payments module,
# switches and a test provider), so the real `online_payments_enabled` check decides every hold.
from tests.events.orders_helpers import events_rail  # noqa: E402,F401
