from apps.makerspaces.kiosk_station_services import COOKIE_NAME, COOKIE_SALT
from apps.makerspaces.station_throttles import StationIpThrottle, StationSessionThrottle


class _ReplaySessionThrottle(StationSessionThrottle):
    """Counted per signed kiosk session, so calls without one never use up a kiosk's budget."""

    cookie_name = COOKIE_NAME
    cookie_salt = COOKIE_SALT


class ReplayPrepareThrottle(_ReplaySessionThrottle):
    scope = "kiosk_replay_prepare"


class ReplayExecuteThrottle(_ReplaySessionThrottle):
    scope = "kiosk_replay_execute"


class ReplayPrepareIpThrottle(StationIpThrottle):
    scope = "kiosk_replay_prepare"


class ReplayExecuteIpThrottle(StationIpThrottle):
    scope = "kiosk_replay_execute"
