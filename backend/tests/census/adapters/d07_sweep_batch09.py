"""Route-local fixtures for the D07 machine, space and member card controls."""
from contextlib import contextmanager
from functools import partial
from unittest.mock import Mock, patch

from tests.census.adapters import d07_sweep_batch09_analytics as analytics
from tests.census.adapters import d07_sweep_batch09_cards as cards
from tests.census.adapters import d07_sweep_batch09_equipment as equipment
from tests.census.adapters import d07_sweep_batch09_hosting as hosting
from tests.census.adapters import d07_sweep_batch09_space as space


CASES = analytics.CASES | cards.CASES | equipment.CASES | hosting.CASES | space.CASES
STORAGE = cards.MEDIA | equipment.DOCUMENTS | space.IMAGES


def configure(op, settings):
    from cryptography.fernet import Fernet

    case = op.bare_name, op.method
    hosting.configure(case, settings)
    # 1290 sweep: keep provider secrets encrypted by the same application fields as production; backend/apps/analytics/services.py:146-163, backend/apps/card_designs/image_adapter/provider.py:96-108 and backend/apps/managed_hosting/models.py:177-188
    if case in analytics.CASES | cards.CUTOUT | {hosting.CHECKOUT, hosting.ONBOARD} and not settings.API_CLIENT_ENC_KEY:
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    if case == space.KEY_EVENTS:
        # 1290 sweep: the search-key writer requires encryption enabled; backend/apps/encryption/rotation.py:88-102
        settings.PII_ENCRYPTION_ENABLED = True


@contextmanager
def smtp_provider():
    # 1290 sweep: verify send acceptance at the backend boundary while the real probe verifies and audits the account; backend/apps/integrations/email.py:36-57 and mail_providers/probe_space.py:34-54
    from tests.census.adapters.d07_factory import public_dns

    def deliver(messages):
        message, = messages
        assert message.from_email == space.SMTP_FROM and len(message.to) == 1
        return 1

    def connect(_backend, **kwargs):
        assert (kwargs["host"], kwargs["port"], kwargs["use_tls"], kwargs["use_ssl"]) == (
            space.SMTP_HOST, 587, True, False)
        return Mock(send_messages=deliver)

    with patch("socket.getaddrinfo", side_effect=public_dns), patch("apps.integrations.email.get_connection", side_effect=connect):
        yield


def prepare_control(op, world, transport, objects):
    # 1290 sweep: bind explicit home selectors before validation for both transports; backend/apps/admin_api/views_machine_session_settings.py:26-34 and views_member_activity.py:95-106
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_factory import prepare
    from tests.census.adapters.d07_sweep_batch07 import _validated_body

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case in equipment.CASES:
            bindings, body, witness = equipment.command(case, world)
        elif case in analytics.CASES:
            bindings, body, witness = analytics.command(case, world)
        elif case in hosting.CASES:
            bindings, body, witness = hosting.command(case, world)
        elif case in cards.CASES:
            bindings, body, witness = cards.command(case, world, objects)
        else:
            bindings, body, witness = space.command(case, world, objects)
    if "makerspace_id" in op.path:
        bindings["makerspace_id"] = world.space.pk
    constructor = partial(_validated_body, body) if body is not None else None
    return prepare(op, world, transport=transport, bindings=bindings, values=body, constructor=constructor), witness


@contextmanager
def restore_storage(op, objects):
    # 1290 sweep: staged bytes must survive the same rollback that restores the upload reservation; backend/apps/maintenance/storage.py:138-158 and backend/apps/card_designs/photos.py:95-116
    if (op.bare_name, op.method) not in STORAGE:
        yield
        return
    previous = objects.copy()
    try:
        yield
    finally:
        objects.clear()
        objects.update(previous)


def for_actor(op, prepared, witness, world, actor, objects):
    case = op.bare_name, op.method
    if case in {(cards.JOBS, "GET"), cards.PHOTO}:
        # 1290 sweep: job ownership and staged upload setup are local to each admitted role; backend/apps/card_designs/views_jobs.py:54-58 and photos.py:28-44
        from apps.tenant_migration.gate_runtime import boundary_tenant_write

        with boundary_tenant_write(world.space.pk):
            return cards.for_actor(case, prepared, witness, world, actor, objects)
    return prepared, witness


def assert_control(op, prepared, response, witness):
    case = op.bare_name, op.method
    if case in equipment.CASES:
        equipment.assert_control(case, prepared, response, witness)
    elif case in analytics.CASES:
        analytics.assert_control(case, response, witness)
    elif case in hosting.CASES:
        hosting.assert_control(case, prepared, response, witness)
    elif case in cards.CASES:
        cards.assert_control(case, response, witness)
    elif case in space.CASES:
        space.assert_control(case, prepared, response, witness)
