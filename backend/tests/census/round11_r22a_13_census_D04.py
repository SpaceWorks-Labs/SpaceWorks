"""Round 22A shard 13 (decisions 627, 760, 898): WhatsApp opt-in challenges.

* ``notification_wa_twilio.TwilioWhatsAppProvider.start_challenge`` / ``notification_wa_meta.MetaWhatsAppProvider.start_challenge``  a proof challenge may be started while ``expires_at > now`` (strict):
  AT the instant the provider refuses (an ELAPSED 10 minute lifetime, never a tenant day); with no candidate number the answer is the instructions text and no network call is made
"""
import pytest
from rest_framework.exceptions import ValidationError

from tests.census.round11_mk_world_census_D04 import mk_world, stamp
from tests.census.round11_r22a_07_census_D04 import _challenge, _config
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

META = {"app_id": "111", "app_secret": "s", "business_account_id": "222", "phone_number_id": "333", "access_token": "tok", "webhook_verify_token": "v"}


def _start(provider, credentials, error):
    def run(invoke, case, patch):
        end = case.bounds[1]
        world = mk_world(case)
        config = _config(world, "whatsapp", provider=provider, enabled=True, personal_enabled=True, integration_identity="r22a-wa", use_platform_sender=False)
        config.set_credentials(credentials)
        config.save(update_fields=["credentials"])
        challenge = _challenge(world, config, end - EDGE)
        stamp(challenge, expires_at=end)
        challenge.refresh_from_db()
        for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
            freeze(patch, at)
            if usable:
                assert "instructions" in invoke(challenge, "r22a-code"), (case.name, at)
            else:
                with pytest.raises(error) as refused:
                    invoke(challenge, "r22a-code")  # strict: AT expires_at the proof challenge is dead
                if provider == "twilio":
                    assert (refused.value.status_code, refused.value.get_codes()) == (400, {"channel": "invalid"})
                else:
                    assert refused.value.args == ("not_configured",)
    return run


def _provider_case(module, owner, tail, provider, credentials, error):
    operation = key(module, owner + "." + tail)

    def run(case, patch):
        from importlib import import_module
        cls = getattr(import_module("apps." + module), owner)
        _start(provider, credentials, error)(lambda challenge, code: cls(challenge.configuration).start_challenge(challenge, code), case, patch)
    return operation, run


CASES = dict((
    _provider_case("integrations.notification_wa_twilio", "TwilioWhatsAppProvider", "start_challenge", "twilio",
                   {"account_sid": "AC" + "1" * 32, "auth_token": "2" * 32, "whatsapp_sender": "+14155550100", "public_base_url": "https://api.example.test"},
                   ValidationError),
    _provider_case("integrations.notification_wa_meta", "MetaWhatsAppProvider", "start_challenge", "meta", META, ValueError),
))
DATABASE_CASES = set(CASES)
