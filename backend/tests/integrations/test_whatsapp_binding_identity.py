"""One WhatsApp binding per (event, audience, locale, feature) (B13 F3). Database-free."""
import pytest
from rest_framework import serializers

from apps.integrations.models_endpoints import WhatsAppTemplate
from apps.integrations.notification_api_serializers import ChannelPatchSerializer

BINDING = {"event": "accepted", "audience": "member"}


def test_two_features_may_bind_the_same_event():
    value = [{**BINDING, "feature": "printing"}, {**BINDING, "feature": "hardware_requests"}, dict(BINDING)]
    assert ChannelPatchSerializer().validate_templates(value) == value


def test_the_same_feature_twice_is_still_refused():
    with pytest.raises(serializers.ValidationError):
        ChannelPatchSerializer().validate_templates([{**BINDING, "feature": "printing"}] * 2)


def test_the_database_identity_includes_the_feature():
    constraint = next(item for item in WhatsAppTemplate._meta.constraints
                      if item.name == "uniq_whatsapp_template_binding")
    assert "feature" in constraint.fields
