"""One live factory join for every D01 decoder and HTTP coverage obligation.

Cache attempts, not coverage claims. Unsupported protocols and domain facts stay
named strict failures. A generated valid body alone never becomes an HTTP proof.
"""
from dataclasses import dataclass

import pytest
from django.db import transaction

from tests.census.adapters.d01_factory import prepare, seeded_world, select_archive
from tests.census.adapters.d01_decoder import prepare_decoder
from tests.census.adapters.d01_schema import same_schema


@dataclass(frozen=True)
class Attempt:
    adapter: object = None
    gap: tuple = ()


@pytest.fixture(scope="module")
def input_factory(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), transaction.atomic():
        world, attempts = seeded_world(), {}

        def attempt(operation, transport="browser"):
            select_archive(operation, world)
            key = operation.key, transport
            if key not in attempts:
                saved_objects = dict(world.objects)
                try:
                    # Successful code-derived fixture rows must remain live for
                    # cached adapters' relation validation. The module's outer
                    # rollback removes them; a failed attempt rolls back here.
                    with transaction.atomic():
                        adapter = prepare(operation, world, transport=transport)
                    attempts[key] = Attempt(adapter=adapter)
                except Exception as error:
                    world.objects.clear()
                    world.objects.update(saved_objects)
                    # Keep unexpected fixture exceptions distinct and visible;
                    # the strict coverage join reports the entire gap mapping.
                    attempts[key] = Attempt(gap=(type(error).__name__, str(error)))
            return attempts[key]

        decoder_attempts = {}

        def decoder_input(operation, variant):
            prepared = attempt(operation)
            if prepared.adapter is not None:
                schema = prepared.adapter.schema
                if same_schema(variant, schema):
                    return prepared
            key = operation.key, id(variant)
            if key not in decoder_attempts:
                saved_objects = dict(world.objects)
                try:
                    with transaction.atomic():
                        adapter = prepare_decoder(operation, variant, world)
                    decoder_attempts[key] = Attempt(adapter=adapter)
                except Exception as error:
                    world.objects.clear()
                    world.objects.update(saved_objects)
                    decoder_attempts[key] = Attempt(gap=(type(error).__name__, str(error)))
            return decoder_attempts[key]

        attempt.decoder = decoder_input
        attempt.world = world
        yield attempt
        transaction.set_rollback(True)
