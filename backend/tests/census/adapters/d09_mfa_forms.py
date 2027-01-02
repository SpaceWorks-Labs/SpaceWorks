"""D09 input adapters for the two session-bridge form views, `/mfa/control/` and `/mfa/reauth/` (round 3).

Both are plain Django function views with no serializer or ModelAdmin: they read `request.POST` by hand and
bound every value they take (`control_mfa`: `code[:64]`; `control_reauthentication`: `password[:1024]`,
`code[:20]`, and a `next` target accepted only by `url_has_allowed_host_and_scheme`). The adapter builds the
real input for each: a hostile oversized form body, and for the reauthentication view an off-site `next`.
It is sent through the real middleware with a real signed-in session and CSRF token (the same
`control_admin_http_census` builders the /control/ adapters use) and must never 5xx, never grant the
authority the view guards (no `ReauthenticationSession` row; the password-only session stays unverified), and
never echo an off-site redirect target. The decoding bounds are tied to the view source, so removing one
turns the record red. The valid input (a live authenticator code) cannot be built without the user's secret;
its only effect is the very session upgrade the refused input is proven not to cause.
"""
import inspect

from django.urls import resolve, reverse

from tests.census.adapters.d09_control import actors
from tests.census.control_admin_http_census import client_for, send

BOUNDS = {"control-mfa": ("[:64]",),
          "control-reauthentication": ("[:1024]", "[:20]", "url_has_allowed_host_and_scheme")}
HOSTILE = {"control-mfa": {"code": "9" * 500},
           "control-reauthentication": {"password": "x" * 5000, "code": "9" * 50}}
OFFSITE = "https://evil.example/steal"


def is_mfa_form(operation):
    return operation.name in BOUNDS and not hasattr(operation.callback, "cls")


def mfa_form_outcomes(operation):
    from apps.accounts import mfa_policy
    from apps.accounts.models_reauthentication import ReauthenticationSession

    name = operation.name
    source = inspect.getsource(inspect.unwrap(operation.callback))
    assert all(bound in source for bound in BOUNDS[name]), (operation.key, "a bound on the form input was removed")
    url = reverse(name)
    assert resolve(url).func is operation.callback, (operation.key, url, "resolved a different callback")
    who = actors()
    # reauthentication needs a verified control session; the MFA view needs a password-only one.
    client = client_for(who.root, verified=(name == "control-reauthentication"))
    before = ReauthenticationSession.objects.count()
    response = send(client, operation.method, url, HOSTILE[name])
    assert response.status_code < 500, (operation.key, url, response.status_code)
    assert ReauthenticationSession.objects.count() == before, (operation.key, "the refused form granted reauthentication")
    if name == "control-mfa":
        assert client.session.get("mfa_source") != mfa_policy.VERIFIED, (operation.key, "a hostile code verified the session")
    else:
        # `next` is decoded on every verb; an off-site target must fall back to /control/.
        page = client.get(url + "?next=" + OFFSITE)
        assert page.status_code < 500 and page.context["next"] == "/control/", (operation.key, "off-site next accepted")
    one = {"path": url, "validated": True, "session_form": True, "refused": {"status": response.status_code},
           "note": "hand-bounded form input; hostile body sent through the real session + CSRF middleware"}
    return {"browser": one, "native": {**one, "note": "the control plane accepts a browser session only"}}
