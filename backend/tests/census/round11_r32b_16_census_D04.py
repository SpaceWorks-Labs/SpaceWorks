"""Round 32 lane B shard 16 (decisions 627, 760, 1016): private-object streaming deadline (an injected clock, no database).

* ``private_upload_transport.stream_private.check``  every chunk is authorized AND checked against ``not_after`` (``clock() >= not_after`` is expired): one microsecond before the deadline the chunk
  streams, at the deadline the stream raises ``asset_expired`` (410) before any byte is read from storage.
"""
import pytest

from tests.census.scenarios_census_D04 import EDGE, key


def stream(case, patch):
    from apps.makerspaces.private_upload_transport import ByteRange, ObjectLocator, PrivateTransportError, stream_private
    not_after = case.bounds[1]
    reads, checks = [], []

    def reader(locator, *, start, length, timeout_seconds):
        reads.append(start)
        return b"x" * length

    def run(instant):
        return list(stream_private(locator=ObjectLocator(bucket="census", key="object"), byte_range=ByteRange(start=0, end=3, total=4, partial=False),
                                   reader=reader, authorize=lambda: checks.append(instant), clock=lambda: instant, not_after=not_after))

    assert run(not_after - EDGE) == [b"xxxx"] and reads == [0], case.name
    assert len(checks) >= 3, (case.name, "authorized before the read, before the chunk and once up front")
    reads.clear()
    with pytest.raises(PrivateTransportError) as gone:
        run(not_after)
    assert (gone.value.code, gone.value.status) == ("asset_expired", 410), case.name
    assert reads == [], (case.name, "expired bytes never touch storage")


CASES = {key("makerspaces.private_upload_transport", "stream_private.check"): stream}
