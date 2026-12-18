"""Exact non-DRF public HTTP contracts (decision 581), without fabricated schemas.

Control's public-origin concealment is an admission proof only. It does not prove
authenticated Django form boundaries. OAuth throttle proofs likewise do not
certify token issuance or protocol form boundaries.
"""
import ast
import inspect
import re
import textwrap
from urllib.parse import urlencode
from functools import lru_cache

from django.conf import settings
from django.core.cache import cache
from django.test import Client, override_settings
from django.urls import get_resolver, resolve, reverse


def contract_for(operation):
    assert not hasattr(operation.callback, "cls"), operation.key
    if operation.path.startswith(("/control/", "/mfa/control/", "/mfa/reauth/")):
        return "control_public_404"
    if operation.view_key == "config.urls.docs_root":
        return "docs_html"
    if operation.view_key == "apps.apiclients.urls_tokens.authorize_redirect":
        return "oauth_consent_redirect"
    if operation.view_key == "apps.apiclients.urls_tokens._protocol_view.<locals>.throttled":
        return "oauth_throttle"
    raise AssertionError((operation.key, "non-DRF behaviour needs an exact contract"))


def mounted_url(operation):
    """Bind URL syntax only; anonymous/refused probes require no domain objects."""
    values = {}
    for converter, name in re.findall(r"<(?:(\w+):)?(\w+)>", operation.path):
        values[name] = ("00000000-0000-4000-8000-000000000001" if converter == "uuid"
                        else 1 if converter == "int" else "census-d01")
    for name, expression in re.findall(r"\(\?P<(\w+)>([^)]+)\)", operation.path):
        values[name] = expression.split("|")[0] if "|" in expression else "census-d01"
    if "<" not in operation.path and not any(token in operation.path for token in ("(?", "^", "$")):
        url = operation.path
    elif operation.name.rsplit(":", 1)[-1] == "<unnamed>":
        url = re.sub(r"\(\?P<(\w+)>[^)]+\)", lambda match: str(values[match[1]]), operation.path)
        url = url.replace("^", "").removesuffix("$")
    else:
        url = reverse(operation.name, kwargs=values)
    match = resolve(url)
    assert_binding(operation, match)
    if operation.name.rsplit(":", 1)[-1] == "<unnamed>":
        assert match.url_name is None
        assert match.namespaces == operation.name.split(":")[:-1]
    else:
        assert match.view_name == operation.name, (operation.key, url, match.view_name)
    return url


def same_callback(resolved, inventoried):
    if resolved is inventoried:
        return True
    left, right = inspect.unwrap(resolved), inspect.unwrap(inventoried)
    # AdminSite.get_urls can rebuild wrapper closures. A bound ModelAdmin method
    # must retain BOTH the implementation and the same registered owner object.
    return (inspect.ismethod(left) and inspect.ismethod(right)
            and left.__func__ is right.__func__ and left.__self__ is right.__self__)


@lru_cache(maxsize=None)
def resolver_mounts(resolver):
    from tests.census.input_inventory_census_D09 import walk
    return tuple(walk(resolver.url_patterns))


def assert_binding(operation, match):
    if same_callback(match.func, operation.callback):
        return "resolved"
    # The census enumerates declarations too: an earlier identical pattern can
    # shadow a later callback (StockTransferAdmin's custom add/ precedes Django's
    # default add/). Prove that exact resolver ordering; test its real HTTP path.
    candidates = [(callback, name) for path, callback, name in resolver_mounts(get_resolver())
                  if path == operation.path]
    own = [index for index, (callback, name) in enumerate(candidates)
           if same_callback(callback, operation.callback) and name == operation.name]
    assert len(own) == 1, (operation.key, "callback must still be registered exactly once")
    assert own[0] > 0, (operation.key, "unexpected callback replacement")
    assert same_callback(candidates[0][0], match.func), (operation.key, "unproven URL shadowing")
    assert candidates[0][1] == match.view_name
    return "shadowed_by_earlier_identical_pattern"


def assert_behaviour(operation):
    contract, url = contract_for(operation), mounted_url(operation)
    # Exercise real CSRF protection with a valid token rather than disabling it.
    client = Client(enforce_csrf_checks=True)
    token = "a" * 32
    client.cookies[settings.CSRF_COOKIE_NAME] = token
    headers = {"HTTP_X_CSRFTOKEN": token, "REMOTE_ADDR": "203.0.113.19"}
    if contract == "control_public_404":
        with override_settings(CONTROL_PLANE_PROXY=False, CONTROL_PLANE_TUNNEL=False):
            response = client.generic(operation.method, url, **headers)
        assert response.status_code == 404
        assert response["Content-Type"] == "text/plain"
        assert response.content == b"Not found."
    elif contract == "docs_html":
        response = client.generic(operation.method, url, **headers)
        assert response.status_code == 200  # docs_root has no method decorator.
        assert response["Content-Type"] == "text/html"
        # The root is a declared static HTML response; compare the entire literal.
        tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(operation.callback))))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "HttpResponse"]
        assert len(calls) == 1
        assert response.content == ast.literal_eval(calls[0].args[0]).encode("utf-8")
    elif contract == "oauth_consent_redirect":
        response = client.generic(operation.method, url + "?state=D01&scope=account%3Aread", **headers)
        assert response.status_code == 302
        base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
        query = urlencode([("state", ["D01"]), ("scope", ["account:read"])], doseq=True)
        assert response["Location"] == base + "/oauth/authorize?" + query
        assert response.content == b""
    else:
        # A real configured zero budget drives the wrapper's own typed refusal;
        # no throttle, provider, view or authentication function is patched.
        cache.clear()
        try:
            with override_settings(PERSON_CREDENTIAL_RATE_PER_MINUTE=0):
                response = client.generic(operation.method, url, **headers)
            assert response.status_code == 429
            assert response.json() == {"error": "slow_down"}
            assert response["Retry-After"] == "60"
            if operation.method != "POST":
                # Recover the wrapped toolkit view, independently of its HTTP
                # response, and pin its exact method contract too.
                wrapped = inspect.unwrap(operation.callback)
                view = inspect.getclosurevars(wrapped).nonlocals["view"].view_class
                allowed = [method.upper() for method in view.http_method_names
                           if hasattr(view, method) or method == "head" and hasattr(view, "get")]
                from django.views import View
                # A custom dispatch may authenticate before checking methods;
                # only Django's unchanged dispatch establishes this 405 oracle.
                if operation.method not in allowed and view.dispatch is View.dispatch:
                    cache.clear()
                    with override_settings(PERSON_CREDENTIAL_RATE_PER_MINUTE=100):
                        refused = client.generic(operation.method, url, **headers)
                    assert refused.status_code == 405
                    assert refused["Allow"] == ", ".join(allowed)
                    assert refused.content == b""
        finally:
            cache.clear()
    return contract
