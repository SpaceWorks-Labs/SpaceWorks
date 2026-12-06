"""WP1 R3a: discover live operations once, independently of the case tables."""
from functools import lru_cache

from django.urls import URLPattern, URLResolver, get_resolver

from tests.modules.switch_matrix_helpers import _methods


@lru_cache(maxsize=1)
def routes():
    def walk(patterns, prefix="", namespace=""):
        for entry in patterns:
            if isinstance(entry, URLResolver):
                child = namespace + (entry.namespace + ":" if entry.namespace else "")
                yield from walk(entry.url_patterns, prefix + str(entry.pattern), child)
            elif isinstance(entry, URLPattern):
                cls = getattr(entry.callback, "cls", None)
                if cls and entry.name and ("/" + prefix).startswith("/api/"):
                    for method in sorted(_methods(entry.callback)):
                        yield namespace + entry.name, method, cls, prefix + str(entry.pattern)
    return tuple(walk(get_resolver().url_patterns))


def operations(module, *, classes=()):
    return tuple((name, method) for name, method, cls, _ in routes()
                 if cls.__module__ == module and (not classes or cls.__name__ in classes))


def assert_cases(actual, cases):
    """A newly mounted method needs a reviewed case; stale cases also fail."""
    assert actual, "The owning route module disappeared"
    assert len(actual) == len(set(actual)), "Duplicate operation identity"
    assert set(actual) == set(cases), {
        "missing_cases": sorted(set(actual) - set(cases)),
        "retired_cases": sorted(set(cases) - set(actual)),
    }


def audit_delta(start):
    from apps.audit.models import AuditLog
    return list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[start:])
