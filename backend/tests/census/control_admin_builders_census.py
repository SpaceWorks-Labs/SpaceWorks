"""Control-plane admin family (decision 621), part 5: valid instance builders.

``control_admin_http_census.minimal_row`` derives a row from a model's required columns. That is enough
until the model (or its database trigger) states a rule the columns cannot show: a membership belongs to a
normal member account and a built-in role, a signing key is 32/64 bytes, a warranty has exactly one host, a
service request sits in a bucket XOR a queue. Each rule below is read from the model's own constraint or
guard and built through the real model, never by relaxing a check:

* ``BUILDERS``: a model whose row needs a hand-built world; the callable returns a FRESH row each call.
* ``OVERRIDES``: column values (or lazy callables) laid over the derived minimal row.
* ``related_row``: the row a required relation points at; a person is always a normal member account
  (platform accounts and inert shells hold no memberships), a space always has its built-in roles.
"""
import uuid

from django.db.models import Max


def member_user():
    from apps.accounts.models import User
    return User.objects.create_user(username="census-" + uuid.uuid4().hex[:12], password="Census member 621!")


def new_space():
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.roles import ensure_default_roles

    tag = uuid.uuid4().hex[:10]
    space = Makerspace.objects.create(name=f"census {tag}", slug=f"census-{tag}")
    ensure_default_roles(space)
    return space


def census_space():
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.roles import ensure_default_roles

    space = Makerspace.objects.order_by("pk").first()
    if space is None:
        return new_space()
    ensure_default_roles(space)
    return space


def staff_membership(role_slug="machine_manager"):
    from tests.accounts.account_factories import grant_staff_role
    return grant_staff_role(member_user(), census_space(), role_slug=role_slug)


def member_membership():
    from tests.accounts.account_factories import make_membership
    return make_membership(member_user(), census_space())


def fresh_row(target):
    """A new, unshared row of ``target`` (a space with its roles, a member account, else the derived row)."""
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    from tests.census.control_admin_http_census import minimal_row

    if target is User:
        return member_user()
    if target is Makerspace:
        return new_space()
    return minimal_row(target, 1)


def related_row(target, depth=0, field=None, unique=False):
    """The row a required relation points at. A unique relation (one-to-one, or in a unique constraint made only
    of relations) needs its own fresh row; a person is always a normal member."""
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    from tests.census.control_admin_http_census import minimal_row

    if unique or (field is not None and field.one_to_one):
        return fresh_row(target) if target in (User, Makerspace) else minimal_row(target, depth + 1)
    if target is User:
        return member_user()
    if target is Makerspace:
        return census_space()
    return target._base_manager.first() or minimal_row(target, depth + 1)


def relation_only_unique_fields(model):
    """Fields that sit in a unique constraint made only of relations (a pair that must be fresh)."""
    from django.db.models import UniqueConstraint

    groups = [c.fields for c in model._meta.constraints if isinstance(c, UniqueConstraint) and c.fields]
    groups += [tuple(g) for g in model._meta.unique_together]
    found = set()
    for group in groups:
        if all(model._meta.get_field(name).is_relation for name in group):
            found.update(group)
    return found


def _next(model, column, **scope):
    return (model._base_manager.filter(**scope).aggregate(top=Max(column))["top"] or 0) + 1


def signing_key():
    from apps.audit.models import AuditSigningKey
    return AuditSigningKey.objects.create(
        makerspace=None, public_key=bytes(32), fingerprint=uuid.uuid4().hex * 2, is_active=False,
        version=_next(AuditSigningKey, "version", makerspace=None), activation_signature=bytes(64))


def signing_rotation():
    from apps.audit.models import AuditSigningKeyRotation
    old, new = signing_key(), signing_key()
    return AuditSigningKeyRotation.objects.create(
        makerspace=None, old_key=old, new_key=new, old_fingerprint=old.fingerprint, new_fingerprint=new.fingerprint,
        old_version=old.version, new_version=new.version, last_old_batch_seq=1, last_old_batch_root=bytes(32),
        payload={}, old_signature=bytes(64), new_signature=bytes(64))


def rotation_event():
    from apps.audit.models import AuditSigningKeyRotationEvent
    return AuditSigningKeyRotationEvent.objects.create(rotation=signing_rotation(), state="PREPARED")


def audit_batch():
    from apps.audit.models import AuditBatch
    return AuditBatch.objects.create(
        makerspace=None, batch_seq=_next(AuditBatch, "batch_seq", makerspace=None), leaf_count=1,
        merkle_root=bytes(32), signature=bytes(64), signer_fingerprint="a" * 64)


def audit_batch_leaf():
    from apps.audit.models import AuditBatchLeaf
    from apps.audit.services import record
    return AuditBatchLeaf.objects.create(batch=audit_batch(), audit_log=record(None, "census.audit_leaf"),
                                         leaf_position=0)


def warranty():
    from apps.machines.models import Machine
    from apps.warranty.models import Warranty
    from tests.census.control_admin_http_census import minimal_row
    machine = minimal_row(Machine)  # the host is one-to-one: a fresh machine each time
    return Warranty.objects.create(makerspace=machine.makerspace, machine=machine)


def membership_additional_role():
    from apps.makerspaces.models import MakerspaceRole
    from apps.makerspaces.models_additional_roles import MembershipAdditionalRole
    # Primary: a staff role that is neither member nor space manager; additional: another combinable built-in.
    membership = staff_membership("inventory_manager")
    role = MakerspaceRole.objects.get(makerspace=membership.makerspace, slug="machine_manager")
    return MembershipAdditionalRole.objects.create(membership=membership, role=role)


def builtin_role():
    from apps.makerspaces.models import MakerspaceRole
    return MakerspaceRole.objects.filter(makerspace=new_space()).order_by("pk").first()


def push_device():
    from apps.integrations.models_push import PushDevice
    from tests.accounts.account_factories import device_grant, make_membership
    from tests.census.control_admin_http_census import value_for

    space, user = census_space(), member_user()
    make_membership(user, space)
    token = uuid.uuid4().hex
    fields = {f.name: f for f in PushDevice._meta.concrete_fields}
    return PushDevice.objects.create(
        token_ciphertext="x" + token, token_fingerprint=token * 2, user=user, makerspace=space,
        device_grant=device_grant(user), provider=value_for(fields["provider"]),
        environment=value_for(fields["environment"]))


BUILDERS = {
    "makerspaces.Makerspace": new_space,
    "makerspaces.MakerspaceRole": builtin_role,
    "makerspaces.MakerspaceMembership": member_membership,
    "makerspaces.MembershipAdditionalRole": membership_additional_role,
    "audit.AuditSigningKey": signing_key,
    "audit.AuditSigningKeyRotation": signing_rotation,
    "audit.AuditSigningKeyRotationEvent": rotation_event,
    "audit.AuditBatch": audit_batch,
    "audit.AuditBatchLeaf": audit_batch_leaf,
    "warranty.Warranty": warranty,
    "integrations.PushDevice": push_device,
}


def _bucket():
    from apps.machines.models import ServiceBucket
    from tests.census.control_admin_http_census import minimal_row
    return minimal_row(ServiceBucket)


def _machine():
    from apps.machines.models import Machine
    return related_row(Machine)


OVERRIDES = {
    # CHECK machaccess_machine_xor_type: exactly one of machine / machine_type.
    "machines.MachineAccessGrant": {"machine": _machine},
    # CHECK machineconsumable_count_xor_grams: grams carries no product.
    "machines.MachineConsumable": {"measurement": "grams"},
    # CHECK service_req_bucket_xor_queue: exactly one of bucket / queue.
    "machines.MachineServiceRequest": {"bucket": _bucket},
    # CHECK machinetype_builtin_is_global: a custom (not built-in) type belongs to a space.
    "machines.MachineType": {"makerspace": census_space},
    # Machine scope is staff authority: the membership is a staff-track row.
    "machines.MembershipMachineScope": {"membership": staff_membership},
    "machines.MembershipMachineTypeScope": {"membership": staff_membership},
    # CHECK label_receipt_is_result: a receipt records a terminal result.
    "devices.LabelPrintResult": {"outcome": "succeeded"},
    # CHECK notification_destination_credential_matches_channel: telegram carries a chat id, no webhook.
    "integrations.NotificationDestination": {"channel": "telegram", "telegram_chat_id": "100200300"},
    # CHECK notification_recipient_kind_matches_target: `members` carries no role and no user.
    "integrations.NotificationRecipient": {"kind": "members"},
    # DB guard accounts_guard_recovery_context: an envelope names a member account of its own context.
    "accounts.PasswordResetEnvelope": {"user": member_user, "context": "member"},
    # LedgerEntry.clean: a manual money-in entry names a receipt category.
    "payments.LedgerEntry": {"category": "other_income"},
    # Payment.clean validates a subject only when it has an id; 0 names no subject row of any space.
    "payments.Payment": {"subject_id": 0},
}


from tests.census import control_admin_builders_domain_census as _domain  # noqa: E402  (needs the names above)

BUILDERS.update(_domain.BUILDERS)
OVERRIDES.update(_domain.OVERRIDES)
INVALID_SEEDS, UNIQUE_VALUES, ADD_PAYLOAD = _domain.INVALID_SEEDS, _domain.UNIQUE_VALUES, _domain.ADD_PAYLOAD
