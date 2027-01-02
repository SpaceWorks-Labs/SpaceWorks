"""A personal or app token never receives a machine's camera address (decision 2283)."""
from unittest.mock import create_autospec
from types import SimpleNamespace

import pytest
from drf_spectacular.generators import SchemaGenerator
from rest_framework import serializers

from apps.apiclients import person_auth
from apps.data_export.fields import ALWAYS_OMITTED
from apps.machines.serializers_machines import MachineSerializer


def _answer(monkeypatch, serializer_class, request):
    monkeypatch.setattr(serializers.ModelSerializer, "to_representation",
                        lambda self, instance: {"id": 1, "camera_feed_url": "rtsp://user:pass@camera"})
    return serializer_class(context={"request": request, "machine_types": []}).to_representation(object())


def _machine_serializers():
    found, queue = [], [MachineSerializer]
    while queue:
        found.append(queue.pop())
        queue += found[-1].__subclasses__()
    return found


def test_a_token_request_is_marked_and_gets_no_camera_address(monkeypatch):
    from apps.machines import serializers_actions  # noqa: F401 -- registers the machine answer subclasses

    monkeypatch.setattr(person_auth, "_admit_session", create_autospec(person_auth._admit_session, return_value=None))
    monkeypatch.setattr(person_auth.person_scopes, "admit", create_autospec(person_auth.person_scopes.admit, return_value=None))
    request = SimpleNamespace()
    person_auth.admit_person(request, None, None, [], None, check_source_gate=False)
    classes = _machine_serializers()
    assert len(classes) > 1
    for serializer_class in classes:
        assert _answer(monkeypatch, serializer_class, request) == {"id": 1}, serializer_class


def test_a_signed_in_console_user_keeps_the_camera_address(monkeypatch):
    assert "camera_feed_url" in _answer(monkeypatch, MachineSerializer, SimpleNamespace())


def test_every_answer_with_a_camera_address_is_a_machine_serializer():
    """A new serializer returning the field must withhold it too, or this names it."""
    schema = SchemaGenerator().get_schema(request=None, public=True)
    carriers = {name for name, part in schema["components"]["schemas"].items()
                if "camera_feed_url" in part.get("properties", {})
                and not part["properties"]["camera_feed_url"].get("writeOnly")}
    ours = {serializer_class.__name__.removesuffix("Serializer") for serializer_class in _machine_serializers()}
    assert carriers - {f"Patched{name}" for name in ours} <= ours, carriers


def test_exports_never_carry_the_camera_address():
    assert ("machines.Machine", "camera_feed_url") in ALWAYS_OMITTED
