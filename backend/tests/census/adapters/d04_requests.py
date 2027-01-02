"""D04 bridge into the shared D01/D06/D09/D10 request factory.

Field generation, serializer discovery, relation selection, authentication and
complete validation belong to that factory. D04 supplies calendar worlds and
independent time oracles; a syntactically valid request is never a time proof.
"""
from dataclasses import dataclass
import re

from django.urls import resolve
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d01_factory import prepare
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter, body_for
from tests.census.input_inventory_census_D09 import Operation

MissingAdapter = UnsupportedAdapter


def serializer_body(serializer, world):
    """Compatibility entry point; keep one sampler and reject invented proofs."""
    body = body_for(serializer, world, overrides=world.values)
    checked = type(serializer)(data=body, context=serializer.context)
    try:
        checked.is_valid(raise_exception=True)
    except ValidationError as error:
        raise MissingAdapter(f"generated body violates the request contract: {error.get_codes()}") from error
    return body


@dataclass
class RequestCase:
    operation: object
    bindings: dict
    body: dict
    serializer_class: type

    def send(self, world, surface):
        request = prepare(self.operation, world, transport=surface,
                          bindings=self.bindings, values=self.body)
        assert request.body == self.body
        return request.send()


def request_case(template, method, world, *, bindings=None):
    parameters = {"makerspace_id": world.space.pk, "makerspace_pk": world.space.pk,
                  "makerspace_slug": world.space.slug, **(bindings or {})}

    def substitute(match):
        if match[1] not in parameters:
            raise MissingAdapter(f"{template}: missing path object {match[1]}")
        return str(parameters[match[1]])

    path = re.sub(r"<(?:\w+:)?(\w+)>", substitute, template)
    match = resolve(path)
    cls = getattr(match.func, "cls", None)
    if cls is None:
        raise MissingAdapter(f"{path}: callback has no DRF serializer contract")
    operation = Operation(template, method.upper(), cls.__module__ + "." + cls.__qualname__,
                          match.func, match.view_name)
    request = prepare(operation, world, bindings=parameters, values=world.values)
    serializer_class = request.schema if isinstance(request.schema, type) else type(request.schema)
    return RequestCase(operation, parameters, request.body, serializer_class)
