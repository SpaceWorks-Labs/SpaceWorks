"""Lane C inventory shard, part 6 (C2): account-merge intents built through the real proof service.

Importing never touches the database. The survivor is the world's actor; the source is a former staff account the way unification
left it (`tests.accounts.merge_helpers.converted`). An intent is created by `account_merge_proofs.start` and, for the preview and
confirm routes, proved by `account_merge_proofs.prove` with the two codes the service MAILED (captured through the same
`dispatch_email` double `merge_helpers.outbox` uses), never by writing a state field. A one-person source passkey is a real COSE key
from a software authenticator generated in the test. Nothing real is read.
"""
MERGE_ROUTES = frozenset({"auth-account-merge-prove", "auth-account-merge-passkey-options", "auth-account-merge-resend",
                          "auth-account-merge-preview", "auth-account-merge-confirm", "auth-account-merge-cancel"})
NEEDS_PROVED = frozenset({"auth-account-merge-preview", "auth-account-merge-confirm"})
OUTBOX = []  # mail captured by `environment` (one list per process; cleared per case)


def environment(operation, settings, monkeypatch):
    if operation.bare_name not in MERGE_ROUTES:
        return
    from types import SimpleNamespace
    from tests.accounts.mfa_helpers import _TEST_KEY
    if not settings.API_CLIENT_ENC_KEY:
        settings.API_CLIENT_ENC_KEY = _TEST_KEY
    OUTBOX.clear()
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: (OUTBOX.append(kw), SimpleNamespace(status="sent"))[1])


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def source(world):
    from apps.accounts.models import User
    from tests.accounts.merge_helpers import converted
    username = f"d07c-merge-src-{world.space.pk}"
    return User.objects.filter(username=username).first() or converted(username)


def _intent(world, operation):
    """The survivor's open intent in the state the route needs: STARTED, PROVED, or (passkey options) a STARTED credentials intent."""
    from apps.accounts import account_merge_proofs as proofs
    from apps.accounts.models_account_merge import AccountMergeIntent as Intent
    from tests.accounts.merge_helpers import codes_to
    name = operation.bare_name
    state = Intent.State.PROVED if name in NEEDS_PROVED else Intent.State.STARTED
    method = Intent.Method.CREDENTIALS if name == "auth-account-merge-passkey-options" else Intent.Method.EMAIL_CODES
    row = Intent.objects.filter(survivor=world.actor, state=state, method=method).order_by("-expires_at").first()
    if row is None:
        origin = source(world)
        if method == Intent.Method.CREDENTIALS:
            _passkey(origin)
        with _admitted(world):
            row = proofs.start(world.actor, origin.username, method)
            if state == Intent.State.PROVED:
                row = proofs.prove(world.actor, row.pk, {"survivor_code": codes_to(OUTBOX, world.actor.email, "survivor")[-1],
                                                         "source_code": codes_to(OUTBOX, origin.email, "source")[-1]})
    world.objects[row._meta.label] = row
    return row


def _passkey(origin):
    """A usable passkey of the source on the browser client's RP ID (`localhost`)."""
    from apps.accounts.models import WebAuthnCredential
    from tests.accounts.passkey_helpers import SoftAuthenticator, b64
    if not WebAuthnCredential.objects.filter(user=origin).exists():
        authenticator = SoftAuthenticator()
        WebAuthnCredential.objects.create(user=origin, credential_id=b64(authenticator.credential_id), public_key=authenticator._cose(),
                                          sign_count=0, transports=["internal"], rp_id="localhost", name="d07-lane-c6")


def merge_intent(operation, world):
    if operation.bare_name not in MERGE_ROUTES:
        return {}
    return {"intent_id": _intent(world, operation).pk}


def merge_facts(operation, world):
    name = operation.bare_name
    if name not in MERGE_ROUTES:
        return {}
    if name == "auth-account-merge-prove":
        from tests.accounts.merge_helpers import codes_to
        _intent(world, operation)
        return {"survivor_code": codes_to(OUTBOX, world.actor.email, "survivor")[-1],
                "source_code": codes_to(OUTBOX, source(world).email, "source")[-1]}
    if name == "auth-account-merge-passkey-options":
        from tests.accounts.merge_helpers import PASSWORD
        return {"password": PASSWORD}
    if name == "auth-account-merge-confirm":
        from apps.accounts.account_merge_preview import build
        _intent(world, operation)  # the digest covers the accounts as the PROVED intent leaves them
        return {"preview_sha256": build(world.actor, source(world))["preview_sha256"]}
    return {}


BUILDERS = (merge_intent,)
FACTS = (merge_facts,)
