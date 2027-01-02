"""screens-01a F2: the station rotate request shape, without a database."""

from apps.events.serializers_station import StationRotateSerializer


def test_rotate_accepts_create_only_and_still_refuses_unknown_fields():
    default = StationRotateSerializer(data={})
    assert default.is_valid() and default.validated_data["create_only"] is False
    first = StationRotateSerializer(data={"create_only": True})
    assert first.is_valid() and first.validated_data["create_only"] is True
    assert not StationRotateSerializer(data={"pin": "12345678"}).is_valid()
