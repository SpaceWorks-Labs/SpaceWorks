import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations.email_provider_serializers import validate_provider_update
from apps.integrations.models import PlatformEmailSettings
from apps.makerspaces.models import Makerspace


@pytest.mark.parametrize(("attrs", "tenant", "message"), [
    ({"email_provider": "", "email_provider_config": {"api_key": "test-key"}}, False,
     "Choose a provider before setting credentials."),
    ({"email_provider": "inherit"}, False, "Platform email cannot inherit tenant settings."),
    ({"email_provider": "ses", "email_provider_config": {"region": "us-east-1", "workload_identity": True}}, True,
     "Tenant SES requires dedicated credentials."),
    ({"email_provider": "smtp"}, False, "SMTP hostname is required."),
])
def test_invalid_provider_settings_use_safe_field_errors(attrs, tenant, message):
    instance = (Makerspace(smtp_from_email="mailer@example.test") if tenant
                else PlatformEmailSettings(from_email="mailer@example.test"))
    with pytest.raises(ValidationError) as exc:
        validate_provider_update(attrs, instance, tenant=tenant)
    assert exc.value.status_code == 400
    assert exc.value.detail == {"email_provider_config": [message]}
    assert exc.value.get_codes() == {"email_provider_config": ["invalid"]}
