"""Domain facts enter the shared complete serializer; transport effects stay exact."""
from tests.census.adapters.d02_replay import prepare_replay
from tests.census.adapters.d02_telemetry import for_request


def request(world, url, *, transport="browser", values=None, method="POST"):
    command = prepare_replay(world, url, transport=transport, values=values, method=method)
    command.telemetry = for_request(world, url, command.prepared.world.native_grant, method)
    return command
