"""Every route that writes an SMTP, bounce or mail-provider secret asks for the password again (2238).

Database-free. The first test reads the source: code that newly writes one of these secrets fails it
until it is listed here with the check that guards it.
"""
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.accounts.reauthentication import RecentAuthenticationRequired
from apps.accounts.reauthentication_control import CONTROL_AUTHORITY_MODELS
from apps.accounts.reauthentication_permissions import require_secret_step_up

APPS = Path(__file__).resolve().parents[2] / "apps"
# Calls that store a secret, hand one to such a call, or build a serializer that does.
WRITES = re.compile(
    r"(?<!def )\b(set_smtp_password|set_bounce_secret|set_email_provider_config|apply_provider_update"
    r"|timing_settings import update_policy|ApiIntegrationSettingsSerializer$)",
    re.MULTILINE,
)
SHARED, BROWSER, CONTROL = "require_secret_step_up(", "(RecentReauthenticationMixin,", "RecentReauthenticationAdminMixin,"
# writer -> (file that guards it, what that file must contain)
GUARDED = {
    "admin_api/serializers_makerspace_mutations.py": ("admin_api/serializers_makerspace_mutations.py", SHARED),
    "admin_api/views_platform.py": ("admin_api/views_platform.py", BROWSER),
    "admin_api/api_client_serializers_integrations.py": ("admin_api/api_client_settings_views.py", BROWSER),
    "admin_api/api_client_settings_views.py": ("admin_api/api_client_settings_views.py", BROWSER),
    "apiclients/admin_clients.py": ("apiclients/admin_clients.py", CONTROL),
    "integrations/email_provider_forms.py": ("accounts/reauthentication_control.py", '"integrations.platformemailsettings"'),
    "integrations/timing_settings.py": ("integrations/views_timing.py", SHARED),
    "integrations/views_timing.py": ("integrations/views_timing.py", SHARED),
    "makerspaces/setup_settings.py": ("makerspaces/setup_settings.py", '"bounce_secret" in settings["notifications"]'),
    # The writer itself; its callers are the lines above.
    "integrations/email_provider_serializers.py": ("integrations/email_provider_serializers.py", "def apply_provider_update("),
}
# Name the serializer without building it for a write.
NOT_WRITERS = {"admin_api/api_client_serializers.py"}


def _read(name):
    return (APPS / name).read_text(encoding="utf-8")


def test_every_code_path_that_writes_a_secret_is_behind_the_password_check():
    writers = {
        path.relative_to(APPS).as_posix() for path in APPS.rglob("*.py")
        if "migrations" not in path.parts and WRITES.search(path.read_text(encoding="utf-8"))
    } - NOT_WRITERS
    assert writers - set(GUARDED) == set(), "a new secret writer needs require_secret_step_up"
    for writer, (guard_file, needed) in GUARDED.items():
        assert needed in _read(guard_file), writer
    assert "integrations.platformemailsettings" in CONTROL_AUTHORITY_MODELS
    assert "apiclients.apiclient" in CONTROL_AUTHORITY_MODELS
    # Both write paths of the general makerspace editor.
    assert _read("admin_api/serializers_makerspace_mutations.py").count("    require_secret_step_up(") == 2


@pytest.mark.parametrize("field", ["smtp_password", "bounce_secret", "email_provider_config"])
def test_a_secret_in_the_write_needs_a_confirmed_request_even_when_it_is_empty(field):
    with pytest.raises(RecentAuthenticationRequired):
        require_secret_step_up(None, {field: ""})
    with pytest.raises(RecentAuthenticationRequired):
        require_secret_step_up(SimpleNamespace(user=object()), {field: "new"})


def test_a_write_without_a_secret_asks_for_nothing():
    require_secret_step_up(None, {"quiet_start": None, "smtp_port": 587})


# names smtp_host as writable -> (file that checks a change of server, what it must contain)
RULE = "require_password_for_smtp_host_change("
SERVER_WRITERS = {
    "admin_api/serializers_makerspaces.py": ("admin_api/serializers_makerspace_mutations.py", RULE),
    "admin_api/views_platform.py": ("admin_api/views_platform.py", RULE),
    "admin_api/api_client_serializers_integrations.py": ("admin_api/api_client_serializers_integrations.py", RULE),
    "apiclients/admin_forms.py": ("apiclients/admin_forms.py", RULE),
    "apiclients/admin_clients.py": ("apiclients/admin_forms.py", RULE),
    "integrations/email_provider_forms.py": ("integrations/email_provider_forms.py", RULE),
    # The platform admin edits SMTP only through that form; the field checks run under the serializers above.
    "integrations/admin.py": ("integrations/admin.py", "PlatformEmailProviderForm"),
    "integrations/email_provider_serializers.py": ("admin_api/views_platform.py", RULE),
}


def test_every_serializer_or_form_that_takes_smtp_host_checks_a_change_of_server():
    surfaces = ("serializers", "forms", "views_platform", "admin")
    writers = {
        path.relative_to(APPS).as_posix() for path in APPS.rglob("*.py")
        if "migrations" not in path.parts and any(part in path.name for part in surfaces)
        and re.search(r"""["']smtp_host["']""", path.read_text(encoding="utf-8"))
    }
    assert writers - set(SERVER_WRITERS) == set(), "a new smtp_host writer needs " + RULE
    for writer, (guard_file, needed) in SERVER_WRITERS.items():
        assert needed in _read(guard_file), writer


def test_setup_refuses_the_bounce_secret():
    from apps.makerspaces.setup_settings import apply_settings

    with pytest.raises(ValidationError, match="timing screen"):
        apply_settings(None, None, {"notifications": {"bounce_secret": "x" * 40}})
