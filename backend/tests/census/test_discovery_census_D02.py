"""Discovery regressions: inherited/nested inputs, aliases and OpenAPI identifiers."""
import ast

import pytest

from tests.census.source_census_D02 import Index, imports
from tests.census.routes_census_D02 import literal

pytestmark = pytest.mark.area_api_contract


def tiny_index(modules):
    source = Index.__new__(Index)
    source.trees, source.symbols, source.aliases, source.paths = {}, {}, {}, {}
    for module, text in modules.items():
        tree = ast.parse(text)
        source.trees[module], source.paths[module] = tree, module.replace(".", "/") + ".py"
        source.aliases[module] = imports(tree, module)
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                source.symbols[module + "." + node.name] = node
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        source.symbols[module + "." + target.id] = node.value
    return source


def test_nested_inherited_input_and_barrel_alias_cannot_escape_the_census():
    source = tiny_index({
        "apps.demo.inputs": "class Command(serializers.Serializer):\n operation_id = serializers.UUIDField()\n"
                            "class EditInput(Command):\n title = serializers.CharField()\n"
                            "class BatchInput(serializers.Serializer):\n items = EditInput(many=True)\n",
        "apps.demo.barrel": "from .inputs import BatchInput as Payload\n",
        "apps.demo.views": "from .barrel import Payload\n"
                           "class Parent(APIView):\n"
                           " @extend_schema(request=Payload, responses={200: Output})\n"
                           " def post(self, request):\n  return Response({})\n"
                           "class Child(Parent):\n pass\n",
    })
    assert "input:operation_id" in source.signals("apps.demo.views.Child", "post")
    keys = {row.key for row in source.operations()}
    assert keys == {"apps.demo.views.Parent:POST", "apps.demo.views.Child:POST"}
    assert keys - {"apps.demo.views.Parent:POST"} == {"apps.demo.views.Child:POST"}


def test_openapi_operation_identifier_and_response_receipt_are_not_request_keys():
    source = tiny_index({"apps.demo.views":
        "class ReceiptSerializer(serializers.Serializer):\n operation_id = serializers.UUIDField()\n"
        "class Plain(APIView):\n"
        " @extend_schema(operation_id='create_thing', responses={201: ReceiptSerializer})\n"
        " def post(self, request):\n  return Response({})\n"})
    assert source.signals("apps.demo.views.Plain", "post") == set()


def test_idempotency_header_promise_is_a_contract_without_a_body_field():
    source = tiny_index({"apps.demo.views":
        "class HeaderOnly(APIView):\n"
        " @extend_schema(parameters=[OpenApiParameter('Idempotency-Key')])\n"
        " def post(self, request):\n  return Response({})\n"})
    assert source.signals("apps.demo.views.HeaderOnly", "post") == {"promise:Idempotency-Key"}


def test_url_prefix_expressions_are_resolved_without_executing_a_urlconf():
    source = tiny_index({"apps.demo.urls": "BASE = 'device/'\nSPACE = 'makerspace/<int:makerspace_id>'\n"})
    assert literal(source, "apps.demo.urls", ast.parse("BASE + 'events'", mode="eval").body) == "device/events"
    assert literal(source, "apps.demo.urls", ast.parse("f'{SPACE}/consents'", mode="eval").body) == "makerspace/<int:makerspace_id>/consents"
    assert literal(source, "apps.demo.urls", ast.parse("unknown()", mode="eval").body) is None


@pytest.mark.parametrize("action", ["rotate", "revoke"])
def test_apiview_business_action_keeps_its_post_input_contract(action):
    from types import SimpleNamespace
    from apps.events.credentials.views import CredentialCommandSerializer, CredentialRevokeView, CredentialRotateView
    from tests.census.adapters.d09_schema import schema_view

    cls = CredentialRotateView if action == "rotate" else CredentialRevokeView
    operation = SimpleNamespace(callback=cls.as_view(), method="POST", path="/schema-probe", key=action)
    view, inspector = schema_view(operation)
    assert view.action == action
    assert inspector.method == "POST"
    assert inspector.get_request_serializer() is CredentialCommandSerializer
