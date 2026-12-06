"""D09 round 3: the identity-only proof, class-level request=None, the clear-image query and the chunk parser."""
import pytest
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from tests.census.adapters.d09_bodies import binary_chunk_outcomes, is_binary_chunk
from tests.census.adapters.d09_identity_only import only_identity
from tests.census.adapters.d09_inputs import classify_input, no_request_level
from tests.census.input_inventory_census_D09 import Operation, operations

pytestmark = pytest.mark.area_api_contract


class IdentityView(APIView):
    def _scoped(self, request, pk):
        return request.user.pk == pk

    def post(self, request, pk):
        self._scoped(request, pk)
        return Response({"by": request.user.pk})


class BodyView(APIView):
    def _scoped(self, request, pk):
        return request.data

    def post(self, request, pk):
        return Response({"by": request.user.pk, "x": request.data})


class HandOffView(APIView):
    def post(self, request, pk):
        return Response(helper(request))


class QueryView(APIView):
    def post(self, request, pk):
        return Response({"q": request.query_params.get("q")})


class SelfRequestView(APIView):
    def post(self, request, pk):
        return Response(self.request.user.pk)


def helper(request):
    return request


@extend_schema(request=None)
class ClassNoRequestView(APIView):
    def post(self, request):
        return Response({"by": request.user.pk})


def test_identity_only_walk_accepts_identity_reads_and_refuses_everything_else():
    assert only_identity(IdentityView().post, IdentityView())
    assert not only_identity(BodyView().post, BodyView())
    assert not only_identity(HandOffView().post, HandOffView())
    assert not only_identity(QueryView().post, QueryView())
    assert not only_identity(SelfRequestView().post, SelfRequestView())


def test_class_level_request_none_is_read_only_without_a_method_override():
    view = ClassNoRequestView()
    assert no_request_level(view.post, view) == "class"
    assert no_request_level(IdentityView().post, IdentityView()) is None
    op = Operation("/d09-r3", "POST", ClassNoRequestView.__module__ + ".ClassNoRequestView",
                   ClassNoRequestView.as_view(), "d09-r3")
    assert classify_input(op).kind == "no_input"


def test_the_chunk_parser_adapter_runs_against_the_live_mount():
    chunk = next(op for op in operations() if is_binary_chunk(op))
    outcome = binary_chunk_outcomes(chunk)
    assert outcome["browser"]["binary_chunk"] is True


def test_the_clear_image_query_refuses_a_malformed_project_id():
    from apps.makerspaces.profile_image_views import ProfileImageClearQuerySerializer as query
    assert query(data={}).is_valid() and query(data={"project_id": "7"}).is_valid()
    for bad in ("abc", "0", "-1", "", "9" * 30):
        assert not query(data={"project_id": bad}).is_valid(), bad
