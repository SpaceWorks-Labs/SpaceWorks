"""Round 13 shard 04 (decisions 832, 898): the channel-usage drain - Redis hour buckets on ELAPSED UTC hours.

``channel_usage.flush_usage`` drains the hourly buckets ``floor(now, hour) - h`` for ``h = 0 .. LOOKBACK_HOURS`` (72). The bucket key is the UTC hour, so a DST change moves nothing.
Same probe clocks as shard 01 (``end - 1us``, ``end``, ``end + 1us``; a fresh tenant per check); the Redis client is an in-memory fake of the verbs the drain uses:

* a bucket at the instant ``end`` (on the hour in every scenario) is drained once ``floor(now) >= bucket``  (False, True, True)
* a bucket ``72 h + 1 h`` older is still inside the lookback at ``end - 1us`` (``floor = end - 1 h``) and outside it from ``end`` on  (True, False, False)
"""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)


class _Pipe:
    def __init__(self, hashes):
        self.hashes, self.keys = hashes, []

    def exists(self, name):
        self.keys.append(name)

    def execute(self):
        return [name in self.hashes for name in self.keys]


class _Redis:
    def __init__(self, hashes):
        self.hashes = hashes

    def pipeline(self):
        return _Pipe(self.hashes)

    def rename(self, source, target):
        self.hashes[target] = self.hashes.pop(source)

    def hgetall(self, name):
        return self.hashes[name]

    def delete(self, name):
        self.hashes.pop(name, None)


def _bucket_row(tenant, value):
    return SimpleNamespace(pk="census-" + uuid4().hex[:12], hour=value)


def _drained(invoke, tenant, at, row):
    from apps.accounts import channel_usage
    from apps.accounts.models_activity import ChannelUsageDay
    hashes = {channel_usage._bucket_key(row.hour): {f"web|{row.pk}|0": "1"}}
    with mock.patch("apps.apiclients.telemetry.get_redis_client", return_value=_Redis(hashes)):
        invoke()
    return [row.pk] if ChannelUsageDay.objects.filter(area=row.pk).exists() else []


_C = "accounts.channel_usage"
CASES = {
    key(_C, "flush_usage"): liveness(key(_C, "flush_usage"), ((_bucket_row, "due_lte", timedelta(0)),
                                                              (_bucket_row, "live_gt", 73 * HOUR)), _drained,
                                     scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
