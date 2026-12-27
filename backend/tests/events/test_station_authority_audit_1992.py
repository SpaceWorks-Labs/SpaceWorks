from inspect import unwrap
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.http import Http404

from apps.events import services, services_station
from apps.hardware_requests.exceptions import workflow_exception_handler


@pytest.mark.parametrize("command", ["rotate", "reveal", "disable"])
def test_station_admin_commands_stop_when_live_authority_is_gone(command):
    supplied = object()
    fresh = object()
    event = SimpleNamespace(pk=31)
    arguments = {"current_password": "example"} if command == "reveal" else {}
    with (
        patch.object(services, "_locked_event", return_value=event),
        patch.object(services_station, "lock_authority", return_value=fresh, autospec=True) as lock,
        patch.object(services_station.event_authority, "require", side_effect=Http404) as require,
        patch.object(services_station, "binding_for_event") as binding,
        pytest.raises(Http404) as error,
    ):
        unwrap(getattr(services_station, command))(event, actor=supplied, **arguments)
    lock.assert_called_once_with(supplied, event)
    require.assert_called_once_with(fresh, event, None)
    binding.assert_not_called()
    response = workflow_exception_handler(error.value, {})
    assert response.status_code == 404
    assert response.data["code"] == "not_found"
