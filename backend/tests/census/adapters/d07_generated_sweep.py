"""The generated-object probes reuse the role matrix's reviewed per-route subjects when the generic world cannot build one.

`d07_factory.prepare` builds the generic aggregate. The role matrix (`test_role_matrix_census_D07.seed_sweep_control`) holds the
reviewed builders for routes whose home request needs a particular state (a confirmed booking inside its check-out window, a
drafted broadcast, a claimed help request...). Those builders run here, under the same storage/provider doubles, as a fallback
only: a generic world that already admits the home request is never replaced, and every probe assertion stays unchanged.
"""
from contextlib import contextmanager


def _matrix():
    from tests.census import test_role_matrix_census_D07 as matrix
    return matrix


def committed(op):
    """Routes the matrix runs outside its harness transaction cannot be rebuilt inside a rollback block."""
    return _matrix().needs_committed_matrix(op)


def control_client(op, role_world, transport):
    from tests.census.adapters import d07_sweep_batch04_cards as cards
    slug = "event_manager" if (op.bare_name, op.method) == cards.SUBMIT else "space_manager"
    return role_world.transports[slug][transport]


@contextmanager
def sweep_world(op, local, transport, role_world, settings):
    """Yield (prepared, storage): the matrix's own preparation of `op` for the home space, io doubles active."""
    matrix = _matrix()
    with matrix.sweep_io(op) as storage:
        matrix.refresh_reauth(role_world)
        if op.cls is not None and op.cls.__module__.startswith("apps.managed_hosting."):
            settings.MANAGED_PLANS_ENABLED = True
        if (op.bare_name, op.method) in matrix.batch09.CASES:
            matrix.batch09.configure(op, settings)
        case = op.bare_name, op.method
        if not settings.API_CLIENT_ENC_KEY and (
                op.bare_name == matrix.batch05_events.STATION
                or case in matrix.batch05_cards.CUTOUT
                or case in matrix.batch12.people.CUTOUTS | matrix.batch12.people.INVITATIONS
                or case in {matrix.batch07.cards.HEALTH, (matrix.batch07.community.STATIONS, "GET"),
                            (matrix.batch07.community.REVEAL, "POST")}):
            from cryptography.fernet import Fernet
            settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
        prepared, _witness = matrix.seed_sweep_control(
            op, local, transport, fixture_storage=storage, event_editor=role_world.actors["event_manager"],
            role_world=role_world, settings=settings)
        yield prepared, storage


@contextmanager
def restored_storage(op, storage):
    """Staged bytes survive the home request's rollback, exactly as the matrix's admitted control keeps them."""
    matrix = _matrix()
    case = op.bare_name, op.method
    with matrix.batch18.restore_storage(case, storage), matrix.batch12.restore_storage(case, storage), \
            matrix.batch05_cards.restore_storage(op, storage), matrix.batch07.restore_storage(op, storage), \
            matrix.batch08.restore_storage(op, storage), matrix.batch09.restore_storage(op, storage):
        yield


@contextmanager
def away_identities():
    """Accounts a reviewed builder creates while seeding the AWAY space carry an `-away` suffix.

    Builders name their fixture people with fixed usernames (`d07-prize-verifier`, `shop-pickup`...), and usernames and emails are
    global: the home subject built in the same case would collide with the foreign one. Only the identity strings change; every
    account is still made by the production `create_user`."""
    from unittest.mock import patch
    from apps.accounts.managers import UserManager

    original = UserManager.create_user

    def create_user(self, username, email=None, *args, **fields):
        if email:
            local, _, domain = email.partition("@")
            email = f"{local}-away@{domain}"
        return original(self, f"{username}-away", email, *args, **fields)

    with patch.object(UserManager, "create_user", create_user):
        yield
