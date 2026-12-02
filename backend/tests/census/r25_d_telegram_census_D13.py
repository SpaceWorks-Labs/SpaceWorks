"""Round 24, lane D (`r25d`): the Telegram link proof readers that read the `notifications` module.

The world is the one of `tests/p2_telegram` (a space manager account, a telegram `ChannelConfiguration` with a bot token, the
Telegram Bot API replaced at `urllib.request.urlopen` and the webhook secret set): `start` mints the challenge, `consume` and
`handle_start` redeem it, `_endpoint_current` re-checks a verified endpoint. Challenges for the redeeming readers are written
directly (the real `start` refuses while the module is off, so it cannot mint one in the off phase); each call uses a fresh
code and a fresh Telegram identity, because a redeemed identity is single-use per configuration. Nothing replaces the switch:
every observation is a persisted row (an endpoint) or the typed refusal. Django is imported lazily.
"""
import json
from contextlib import contextmanager

from tests.census.r18_support_census_D13 import APPS, ns, value_case

I = APPS + 'integrations/'
SECRET = 'd13-r25d-secret'


def seed_telegram(space):
    from apps.integrations.models_endpoints import ChannelConfiguration
    from tests.return_helpers import make_member
    user = make_member('d13-r25d-tg-' + str(space.pk), space)
    config = ChannelConfiguration.objects.create(makerspace=space, channel='telegram', provider='telegram', enabled=True,
                                                 personal_enabled=True, room_enabled=True,
                                                 integration_identity='d13-r25d-installation')
    config.set_credentials({'bot_token': '12345:private-token'})
    config.save(update_fields=['credentials'])
    space._d13_r25d_tg = ns(user=user, config=config, count=[0])


@contextmanager
def telegram_environment():
    from unittest import mock
    from django.test import override_settings
    response = mock.MagicMock()
    response.status = 200
    response.__enter__.return_value = response
    response.read.return_value = json.dumps({'ok': True, 'result': {'id': 12345, 'is_bot': True, 'username': 'SpaceWorksBot'}}).encode()
    with override_settings(TELEGRAM_WEBHOOK_SECRET=SECRET, TELEGRAM_API_URL='https://telegram.invalid'), \
            mock.patch('urllib.request.urlopen', side_effect=lambda request, timeout=None: response):
        yield


def _fresh_identity(space):
    c = space._d13_r25d_tg
    c.count[0] += 1
    return 7000000 + space.pk * 100 + c.count[0]


def _challenge(space):
    """A live challenge for the seeded account with a known code (what `start` would have written)."""
    import secrets
    from datetime import timedelta
    from django.utils import timezone
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    from apps.integrations.notification_proofs import digest
    c, code, now = space._d13_r25d_tg, secrets.token_urlsafe(16), timezone.now()
    c.config.refresh_from_db()
    row = NotificationEndpointChallenge.objects.create(
        makerspace=space, user=c.user, configuration=c.config, integration_generation=c.config.generation,
        integration_identity=c.config.integration_identity, code_digest=digest(code), expires_at=now + timedelta(minutes=10),
        consented_at=now, consent_version='v1')
    return row, code


def _start(space, key):
    """'refused' only for the typed module refusal `start` raises when `notifications` is off for the makerspace."""
    from datetime import timedelta
    from django.utils import timezone
    from rest_framework.exceptions import ValidationError
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    from apps.integrations.notification_proofs import start
    c = space._d13_r25d_tg
    NotificationEndpointChallenge.objects.filter(makerspace=space).update(created_at=timezone.now() - timedelta(minutes=2))
    with telegram_environment():
        try:
            start(c.user, c.config, 'v1')
        except ValidationError as exc:
            return 'refused' if 'module is disabled' in str(exc.detail) else 'reached'
    return 'reached'


def _consume(space, key):
    """'reached' when the proof was redeemed into a verified endpoint, 'refused' when the redemption was refused."""
    from rest_framework.exceptions import ValidationError
    from apps.integrations.notification_proofs import consume
    from apps.integrations.notification_providers import EndpointProof
    c = space._d13_r25d_tg
    row, code = _challenge(space)
    identity = str(_fresh_identity(space))
    proof = EndpointProof(code, identity, c.config.integration_identity, identity, private=True)
    try:
        consume(c.config, proof, expected_user_id=c.user.pk, expected_challenge_id=row.pk)
    except ValidationError:
        return 'refused'
    return 'reached'


def _handle_start(space, key):
    """'reached' when the private /start update redeemed the challenge (a new live endpoint), else 'refused'."""
    from types import SimpleNamespace
    from apps.integrations.notification_telegram_callbacks import handle_start
    _, code = _challenge(space)
    identity = _fresh_identity(space)
    request = SimpleNamespace(headers={'X-Telegram-Bot-Api-Secret-Token': SECRET}, data={
        'update_id': 1, 'message': {'text': f'/start {code}', 'chat': {'id': identity, 'type': 'private'},
                                    'from': {'id': identity, 'is_bot': False}}})
    before = _all_endpoints(space)
    with telegram_environment():
        handle_start(request)
    return 'reached' if _all_endpoints(space) > before else 'refused'


def _all_endpoints(space):
    """Every endpoint row of the configuration: a redemption always adds one (it revokes, never reuses, the previous)."""
    from apps.integrations.models_endpoints import NotificationEndpoint
    return NotificationEndpoint.objects.filter(configuration=space._d13_r25d_tg.config).count()


def _fresh_endpoint(space):
    """A verified endpoint at the CURRENT generation: switching `notifications` off rotates the configuration generation and
    revokes the live endpoints (retained, never reused), so each call proves its own."""
    from django.utils import timezone
    from apps.integrations.models_endpoints import NotificationEndpoint
    c = space._d13_r25d_tg
    c.config.refresh_from_db()
    NotificationEndpoint.objects.filter(configuration=c.config, revoked_at=None).update(revoked_at=timezone.now(),
                                                                                       verification_state='revoked')
    identity = str(_fresh_identity(space))
    now = timezone.now()
    return NotificationEndpoint.objects.create(
        makerspace=space, user=c.user, channel='telegram', provider='telegram', destination=identity,
        provider_subject=identity, identity_digest=f'{int(identity):064d}', configuration=c.config,
        integration_identity=c.config.integration_identity, integration_generation=c.config.generation, verified_at=now,
        consented_at=now, consent_version='v1')


def _endpoint_current(space, key):
    from apps.integrations.notification_telegram import TelegramProvider
    c = space._d13_r25d_tg
    return bool(TelegramProvider(c.config)._endpoint_current(_fresh_endpoint(space)))


def _reached(key, on):
    return 'reached' if on else 'refused'


MODULES = ('notifications', 'telegram')
CASES = {
    'r25d_proof_start': value_case(I + 'notification_proofs.py', 'start', ('notifications',), _start, _reached,
                                   modules=MODULES, seed=seed_telegram),
    'r25d_proof_consume': value_case(I + 'notification_proofs.py', 'consume', ('notifications',), _consume, _reached,
                                     modules=MODULES, seed=seed_telegram),
    'r25d_telegram_start': value_case(I + 'notification_telegram_callbacks.py', 'handle_start', ('notifications',),
                                      _handle_start, _reached, modules=MODULES, seed=seed_telegram),
    'r25d_endpoint_current': value_case(I + 'notification_telegram.py', 'TelegramProvider._endpoint_current', ('notifications',),
                                        _endpoint_current, lambda key, on: on, modules=MODULES, seed=seed_telegram),
}
