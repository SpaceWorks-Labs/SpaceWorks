"""Kiosk-named Station throttles; scopes are separate from the event Station's."""

from apps.makerspaces.kiosk_station_services import COOKIE_NAME, COOKIE_SALT
from apps.makerspaces.station_throttles import (
    StationActorThrottle,
    StationIpThrottle,
    StationSessionThrottle,
    StationTokenThrottle,
)


class KioskStationPinTokenThrottle(StationTokenThrottle):
    scope = "kiosk_station_pin_token"


class KioskStationPinIpThrottle(StationIpThrottle):
    scope = "kiosk_station_pin_ip"


class KioskStationSessionThrottle(StationSessionThrottle):
    scope = "kiosk_station_session"
    cookie_name = COOKIE_NAME
    cookie_salt = COOKIE_SALT


class KioskOperatorLeaseThrottle(StationActorThrottle):
    scope = "kiosk_operator_lease"


class KioskStationRevealThrottle(StationActorThrottle):
    """Fixed at 5/hour per user; reveal is also behind a current-password step-up."""

    scope = "kiosk_station_reveal"
