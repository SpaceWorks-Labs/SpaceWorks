"""Mounted family selection and conservative scalar-read classification.

Selection supplies obligations, never expected responses. Every selected mount is
sent by its concrete path; reverse(name) cannot stand in for a second alias.
"""
import re

from django.urls import resolve
from rest_framework import generics, mixins, serializers
from rest_framework.views import APIView

from tests.census.discovery_census_D10 import http_routes

INCIDENT_OWNER = "apps.maintenance.incidents.views"
QR_OWNER = "apps.operations.views_qr_batches"
QR_METHODS = {
    ("QrPrintBatchListCreateView", "GET"), ("QrPrintBatchListCreateView", "POST"),
    ("QrPrintBatchDetailView", "GET"), ("QrPrintBatchItemView", "POST"),
    ("QrPrintBatchDownloadView", "GET"), ("AssetGenerateView", "POST"), ("AssetQrView", "POST"),
}
INCIDENT_METHODS = {
    ("IncidentListView", "GET"), ("IncidentListView", "POST"),
    ("IncidentDetailView", "GET"), ("IncidentDetailView", "PATCH"),
    ("IncidentActionListView", "POST"), ("IncidentActionDetailView", "PATCH"),
    ("MemberIncidentView", "GET"), ("MemberIncidentView", "POST"),
}
PARAMETER = re.compile(r"<(?:(\w+):)?(\w+)>")


def family_routes(owner):
    return tuple(route for route in http_routes() if route.view_cls.__module__ == owner)


def concrete_path(route, space, *, pk=None):
    values = {"makerspace_id": space.pk, "makerspace_slug": space.slug, "pk": pk}

    def replace(match):
        converter, name = match.groups()
        assert converter in {None, "int", "slug"}, (route.key, "unsupported converter", converter)
        assert name in values and values[name] is not None, (route.key, "missing binding", name)
        return str(values[name])

    assert not any(token in route.template for token in ("^", "$", "(?")), route.key
    path = PARAMETER.sub(replace, route.template)
    matched = resolve(path)
    assert matched.view_name == route.name, (route.key, matched.view_name)
    assert matched.func.cls is route.view_cls, (route.key, "shadowed callback")
    actions = getattr(matched.func, "actions", {})
    handler = getattr(matched.func.cls, actions.get(route.method.lower(), route.method.lower()))
    assert handler is route.handler, (route.key, "changed handler")
    return path


def scalar_read_reason(route):
    """Only the unchanged DRF retrieve + scalar serializer pipeline qualifies.

    A custom GET, retrieve, serializer constructor/class selector or representation
    loses this reason. A ListAPIView or a method annotated bodyless never qualifies.
    """
    cls = route.view_cls
    if route.method != "GET" or cls is None:
        return None
    if cls.dispatch is not APIView.dispatch or cls.finalize_response is not APIView.finalize_response:
        return None
    if getattr(cls, "retrieve", None) is not mixins.RetrieveModelMixin.retrieve:
        return None
    inherited_gets = {generics.RetrieveAPIView.get, generics.RetrieveUpdateAPIView.get,
                      generics.RetrieveDestroyAPIView.get, generics.RetrieveUpdateDestroyAPIView.get}
    if route.handler not in inherited_gets | {mixins.RetrieveModelMixin.retrieve}:
        return None
    if (getattr(cls, "get_serializer", None) is not generics.GenericAPIView.get_serializer
            or getattr(cls, "get_serializer_class", None) is not generics.GenericAPIView.get_serializer_class):
        return None
    schema = getattr(cls, "serializer_class", None)
    if not isinstance(schema, type) or not issubclass(schema, serializers.BaseSerializer):
        return None
    if issubclass(schema, serializers.ListSerializer):
        return None
    if schema.__new__ is not serializers.BaseSerializer.__new__:
        return None
    if schema.to_representation not in {serializers.Serializer.to_representation,
                                       serializers.ModelSerializer.to_representation}:
        return None
    return (f"{cls.__module__}.{cls.__name__} uses unchanged DRF retrieve of one object and "
            f"{schema.__module__}.{schema.__name__}'s scalar representation; no row-list pagination applies.")


def read_reasons():
    return {route.key: reason for route in http_routes()
            if (reason := scalar_read_reason(route)) is not None}
