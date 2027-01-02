"""Decision 581: non-DRF mounts are visible, including unsupported write methods.

These are protocol/boundary assertions, not proof of an admitted control workflow.
Unknown protocols remain ordinary coverage failures, never implicit exemptions.
"""
from dataclasses import dataclass
from functools import lru_cache
import inspect
import re

from django.urls import URLPattern, URLResolver, get_resolver, resolve
from django.utils.regex_helper import normalize
from rest_framework.views import APIView

WRITES = ("POST", "PUT", "PATCH", "DELETE")


@dataclass(frozen=True)
class ProtocolMount:
    template: str
    name: str
    callback: object
    patterns: tuple
    position: int = 0

    @property
    def cls(self):
        return getattr(self.callback, "cls", None) or getattr(self.callback, "view_class", None)

    @property
    def owner(self):
        target = self.cls or inspect.unwrap(self.callback)
        return target.__module__ + "." + target.__qualname__

    @property
    def key(self):
        return f"{self.template} [{self.name}; {self.owner}]"


@lru_cache(maxsize=1)
def non_drf_mounts():
    found = []

    def walk(patterns, prefix="", namespaces=(), parents=()):
        for entry in patterns:
            template = prefix + str(entry.pattern)
            chain = (*parents, entry.pattern)
            if isinstance(entry, URLResolver):
                child = namespaces + ((entry.namespace,) if entry.namespace else ())
                walk(entry.url_patterns, template, child, chain)
            elif isinstance(entry, URLPattern):
                callback = entry.callback
                cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
                if cls is not None and issubclass(cls, APIView):
                    continue
                name = ":".join((*namespaces, entry.name or "<unnamed>"))
                found.append(ProtocolMount("/" + template.lstrip("^/"), name, callback, chain, len(found)))

    walk(get_resolver().url_patterns)
    assert len({mount.key for mount in found}) == len(found), "Duplicate non-DRF mount identity"
    return tuple(sorted(found, key=lambda mount: mount.key))


def classification(mount, method):
    # #189/#191's external-peer concealment must apply before any write handler.
    if mount.template.startswith(("/control/", "/mfa/control/", "/mfa/reauth/")):
        return "external_control"
    if mount.owner == "config.urls.docs_root":
        return "static_docs"
    # Reuse the D01 protocol adapter, including real CSRF and throttle settings.
    # #196 specifies library-owned OAuth protocols; #581 requires exact assertions.
    if mount.owner == "apps.apiclients.urls_tokens.authorize_redirect":
        return "oauth_consent_redirect"
    if mount.owner == "apps.apiclients.urls_tokens._protocol_view.<locals>.throttled":
        return "oauth_throttle"
    cls = mount.cls
    if cls is not None and (method.lower() not in cls.http_method_names
                            or not callable(getattr(cls, method.lower(), None))):
        return "method_not_allowed"
    return "unreviewed"


def concrete_path(mount):
    """Bind scalar paths only for protocol refusal, never for object-state proof."""
    parts = []
    for pattern in mount.patterns:
        variants = normalize(pattern.regex.pattern)
        text, names = variants[0]
        converters = getattr(pattern, "converters", {})
        values = {}
        for name in names:
            converter = converters.get(name)
            kind = type(converter).__name__
            values[name] = ("00000000-0000-0000-0000-000000000001" if kind == "UUIDConverter"
                            else "1" if kind == "IntConverter" or name == "object_id" else "census-d10")
            group = re.search(r"\(\?P<" + re.escape(name) + r">([^()]+)\)", pattern.regex.pattern)
            if converter is None and group:
                alternatives = group[1].split("|")
                if all(re.fullmatch(r"[\w-]+", value) for value in alternatives):
                    values[name] = alternatives[0]  # e.g. Django admin's installed app-label union.
        parts.append(text % values if names else text)
    path = "/" + "".join(parts).lstrip("/")
    assert_binding(mount, resolve(path), non_drf_mounts())
    return path


def assert_binding(mount, match, mounts):
    """Only an earlier identical mount can shadow a registered callback.

    Custom ModelAdmin.get_urls() prepends handlers to Django's default routes.
    Retain both declarations and prove the winner instead of dropping the latter
    or accepting an arbitrary callback reached by a guessed address.
    """
    if match.func is not mount.callback:
        winners = [other for other in mounts if other.template == mount.template
                   and other.position < mount.position and other.callback is match.func
                   and other.name == match.view_name]
        assert len(winners) == 1, (mount.key, match.view_name, "Not an earlier identical mount")
        mount = winners[0]
    if mount.name.endswith("<unnamed>"):
        assert match.url_name is None, (mount.key, match.view_name)
    else:
        assert match.view_name == mount.name, (mount.key, match.view_name)
    return mount


def assert_oauth_protocol(mount, method, kind):
    from tests.census.adapters.d01_nondrf import assert_behaviour
    from tests.census.input_inventory_census_D09 import Operation

    operation = Operation(concrete_path(mount), method, mount.owner, mount.callback, mount.name)
    assert assert_behaviour(operation) == kind


def allowed_methods(mount):
    cls = mount.cls
    # Django View.setup supplies HEAD when GET exists, before dispatch.
    return ", ".join(method.upper() for method in cls.http_method_names
                     if callable(getattr(cls, method, None))
                     or (method == "head" and callable(getattr(cls, "get", None))))
