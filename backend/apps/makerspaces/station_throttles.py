import hashlib

from django.core import signing
from rest_framework.throttling import SimpleRateThrottle

from apps.makerspaces.station_sessions import read_session


class StationTokenThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        token = str(view.kwargs.get("public_token", ""))
        if not token:
            return None
        ident = hashlib.sha256(token.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class StationIpThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class StationSessionThrottle(SimpleRateThrottle):
    """Budget for routes that need a signed station session cookie.

    Each signed session has its own budget. A caller without one is counted by address, never by the station's
    public token: the token is in the tablet's address bar, so a shared bucket let anyone lock the desk out.
    The view still decides whether the session is live; this only picks whose budget the request spends.
    """

    cookie_name = ""
    cookie_salt = ""

    def get_cache_key(self, request, view):
        ident = f"ip:{self.get_ident(request)}"
        try:
            payload = read_session(request.COOKIES.get(self.cookie_name, ""), salt=self.cookie_salt)
            if payload["public_token"] == str(view.kwargs.get("public_token", "")):
                ident = f"session:{payload['session_id']}"
        except (signing.BadSignature, KeyError, TypeError):
            pass
        return self.cache_format % {"scope": self.scope, "ident": ident}


class StationActorThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": user.pk}
