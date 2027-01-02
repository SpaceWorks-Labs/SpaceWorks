"""Count transport analytics separately from replay effects (573/576).

accounts/channel_usage.py::record_call counts every authenticated HTTP call,
including valid retries. Its cron-mode buffer flushes every 60 seconds; letting
that clock choose the flushing request caused two r4 fingerprint failures.
Drain deterministically and prove each call/flow row's exact expected +1.
No domain/audit row or analytics scope/identity is excluded.
"""
from dataclasses import dataclass, field


def rows():
    from apps.accounts.models_activity import ChannelUsageDay
    return {row["id"]: row for row in ChannelUsageDay.objects.values()}


@dataclass
class CallTelemetry:
    channel: str
    area: str
    space_id: object
    calls: int = 0
    row_id: object = None
    flow: str | None = None
    observed_calls: dict = field(default_factory=dict)

    def observe(self):
        """Choose the counter row before the first request, so that request's +1 is measured like any other."""
        from apps.accounts.models_activity import ChannelUsageDay
        from django.utils import timezone
        from datetime import UTC

        if self.row_id is None:
            row, _created = ChannelUsageDay.objects.get_or_create(
                channel=self.channel, area=self.area, makerspace_id=self.space_id,
                day=timezone.now().astimezone(UTC).date(), defaults={"count": 0})
            self.row_id = row.pk
            self.observed_calls.setdefault(row.pk, 0)

    def send(self, sender):
        from apps.apiclients.telemetry import get_redis_client
        from apps.accounts.channel_usage import flush_local_buffer
        from apps.accounts.models_activity import ChannelUsageDay
        from django.utils import timezone
        from datetime import UTC

        if get_redis_client() is not None:
            from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
            raise UnsupportedAdapter("D02 cron-mode analytics proof needs a separate Redis bucket observer")
        flush_local_buffer()  # Previous test's process buffer is outside this request.
        before = rows()
        day = timezone.now().astimezone(UTC).date()
        response = sender()
        flush_local_buffer()
        # The response and buffered observation must belong to the same UTC day.
        assert timezone.now().astimezone(UTC).date() == day, "Retry crossed the telemetry day boundary"
        after = rows()
        # Response middleware counts one successful POST flow independently of
        # the authenticated call. Its route vocabulary, not observed DB rows,
        # determines this second exact +1 expectation.
        areas = [self.area]
        if self.flow and 200 <= response.status_code < 300:
            areas.append("flow:" + self.flow)
        changed = set()
        for area in areas:
            row = ChannelUsageDay.objects.get(channel=self.channel, area=area,
                                             makerspace_id=self.space_id, day=day)
            old = before.get(row.pk)
            assert row.count == (old["count"] if old else 0) + 1
            if old is not None:
                assert {**after[row.pk], "count": old["count"]} == old
            changed.add(row.pk)
            self.observed_calls[row.pk] = self.observed_calls.get(row.pk, 0) + 1
            if area == self.area:
                self.row_id = row.pk
        others_after = {pk: value for pk, value in after.items() if pk not in changed}
        others_before = {pk: value for pk, value in before.items() if pk not in changed}
        # Same exactness; the message names the unexpected analytics row (round-8 registration failure).
        assert others_after == others_before, {
            "unexpected_new": [v for pk, v in others_after.items() if pk not in others_before],
            "unexpected_changed": [v for pk, v in others_after.items() if pk in others_before and v != others_before[pk]]}
        self.calls += 1
        return response


def for_request(world, path, native_grant, method="POST", selected=True):
    from types import SimpleNamespace
    from django.urls import resolve
    from apps.accounts.channel_activity import _web_space_id
    from apps.accounts.channel_usage import PHONE_PLATFORM_CHANNEL, area_for
    from apps.accounts.models_devices import DeviceGrant

    request = SimpleNamespace(resolver_match=resolve(path))
    if native_grant is None:
        channel, space_id = "web", _web_space_id(request, world.actor)
    else:
        grant = DeviceGrant.objects.select_related("registration").get(pk=native_grant)
        # note_phone_request attributes a native call to the SELECTED makerspace only (none without the header).
        channel, space_id = PHONE_PLATFORM_CHANNEL[grant.registration.platform], world.space.pk if selected else None
    from apps.accounts.channel_middleware import FLOW_ROUTES
    flow = FLOW_ROUTES.get(request.resolver_match.url_name) if method == "POST" else None
    return CallTelemetry(channel, area_for(request), space_id, flow=flow)
