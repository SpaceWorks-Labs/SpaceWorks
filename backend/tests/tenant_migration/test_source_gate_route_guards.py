"""The routed half of the source-gate guard: what the source scan cannot see. Needs no database."""
import pytest
from django.urls import path
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tenant_migration import source_gate_route_guards as guard
from apps.tenant_migration.gate_runtime import tenant_write
from apps.tenant_migration.source_gate_guards import SourceGateCoverageError, validate_http_coverage


def _refused(view):
    with pytest.raises(SourceGateCoverageError):
        guard.check_view(view, {}, SourceGateCoverageError)


class _Open(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        return Response()


def test_a_handler_and_permission_a_view_inherits_are_checked():
    _refused(type("Inherited", (_Open,), {}))


def test_a_view_built_by_a_factory_may_not_drop_the_gate_authenticator():
    class OwnAuthentication:
        pass

    _refused(type("Built", (APIView,), {"authentication_classes": [OwnAuthentication], "post": _Open.post}))


def test_a_handler_that_takes_the_gate_passes():
    def post(self, request):
        with tenant_write(1):
            return Response()

    guard.check_view(type("Gated", (_Open,), {"post": post}), {}, SourceGateCoverageError)


def test_a_plain_django_view_needs_a_declaration():
    def undeclared(request):
        return None

    _refused(undeclared)


def test_a_router_action_is_checked_under_its_own_name():
    view = type("Routed", (APIView,), {"permission_classes": [AllowAny], "create": _Open.post})
    with pytest.raises(SourceGateCoverageError):
        guard.check_view(view, {"post": "create"}, SourceGateCoverageError)


def test_the_coverage_check_reads_the_routes(monkeypatch):
    seen = []
    monkeypatch.setattr(guard, "validate_routed_views", seen.append)
    validate_http_coverage()
    assert seen == [SourceGateCoverageError]


def test_a_closure_outside_the_control_plane_is_a_view_like_any_other():
    def factory():
        def built(request):
            return None
        return built

    closure = factory()
    closure.__module__ = "apps.probe"
    assert [view for view, _ in guard.routed_views([path("api/probe", closure)])] == [closure]
    assert not list(guard.routed_views([path("control/probe", closure)]))


@pytest.mark.parametrize("name", ["ROUTED_ANONYMOUS_EXEMPTIONS", "ROUTED_ANONYMOUS_PARTICIPANTS"])
def test_a_routed_declaration_for_a_handler_that_is_gone_is_refused(monkeypatch, name):
    monkeypatch.setitem(getattr(guard, name), "apps.gone.GoneView.post", "stale")
    with pytest.raises(SourceGateCoverageError, match="stale routed"):
        guard.validate_routed_views(SourceGateCoverageError)


def test_a_view_from_outside_our_apps_is_read_too():
    def foreign(request):
        return None

    foreign.__module__, foreign.__qualname__ = "somelibrary.views", "foreign"
    assert [view for view, _ in guard.routed_views([path("api/probe", foreign)])] == [foreign]
    _refused(foreign)
