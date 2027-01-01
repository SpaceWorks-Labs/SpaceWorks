"""People created by a PORTABLE import (one account per person; #128 C-18, #137 Q-B1).

A CREATE decision makes a walk-in -- an account with no email and no usable password --
unless the archive's credential block carries this person's sign-in credentials. Then the
person is created as a real account (username, email re-stamped unverified, names) so the
travelled password, authenticator and passkeys let them sign in on the target. An email
already held by a target person refuses the import: link that person instead (nothing ever
merges on an email).
"""

from apps.accounts.models import User
from apps.accounts.principal_guards import refuse_anonymous_requester_access_mutation
from apps.audit import services as audit
from apps.accounts.username_allocation import allocate_username
from config.locale_registry import canonicalize

from .archive_stream import database_value
from .insertion_errors import IdentityResolutionError

_ACCESS_RANK = {status: rank for rank, status in enumerate((
    User.AccessStatus.ACTIVE, User.AccessStatus.RESTRICTED, User.AccessStatus.SUSPENDED,
))}


def _source_standing(source):
    status = source.get("access_status", User.AccessStatus.ACTIVE)
    if status not in _ACCESS_RANK:
        raise IdentityResolutionError("The archived person's access_status is invalid.")
    return {"access_status": status, "restriction_reason": source.get("restriction_reason", "")}


def restriction_notice_spaces(source, target):
    """The spaces `merge_person_standing` will serialise on, when it will change this person at all."""
    if _ACCESS_RANK[_source_standing(source)["access_status"]] <= _ACCESS_RANK[target.access_status]:
        return set()
    from apps.accounts.staff_account_lifecycle import _access_notice_spaces
    return _access_notice_spaces(target.pk)


def lock_notice_spaces(space_ids):
    """Taken before the first person is locked: spaces and their fences stand above accounts in the lock order."""
    if space_ids:
        from apps.accounts.staff_account_lifecycle import _lock_access_notice_spaces
        _lock_access_notice_spaces(space_ids)


def merge_person_standing(source, target, actor):
    standing = _source_standing(source)
    if _ACCESS_RANK[standing["access_status"]] <= _ACCESS_RANK[target.access_status]:
        return
    refuse_anonymous_requester_access_mutation(target)
    previous = target.access_status
    for field, value in standing.items():
        setattr(target, field, value)
    target.save(update_fields=tuple(standing))
    audit.record(actor, "user.access_restricted", target=target, meta={
        "from": previous, "to": target.access_status, "status": target.access_status,
    })
    from django.db import transaction
    from apps.card_designs.staff_card_hooks import after_user_access_changed
    transaction.on_commit(lambda: after_user_access_changed(actor, target), robust=True)


def audit_staff_grant(job, source_id, target):

    audit.record(job.actor, "tenant_migration.staff_roles_granted", makerspace=job.target_makerspace,
                 target=target, meta={"import_id": str(job.pk), "source_user_id": str(source_id)})


def create_person(source, target_pk, credentials, target):
    """A created person: a walk-in, or with travelled credentials a person who signs in."""
    if not credentials:
        _create_walk_in(source, target_pk)
        return 0
    from .credential_block import install_credentials
    user = create_signing_person(source, target_pk)
    install_credentials(user, credentials, target=target)
    return 1


def create_signing_person(source, target_pk):
    from django.db.models.functions import Lower

    from apps.accounts.staff_identity import account_q

    email = (source.get("email") or "").strip()
    holder = User._base_manager.annotate(address=Lower("email")).filter(
        account_q(), address=email.lower()).values_list("pk", "email_verified_at").first() if email else None
    if holder:
        from .decisions_check import holder_text

        raise IdentityResolutionError(holder_text(source["id"], holder[0], holder[1] is not None))

    def create(username):
        user = User(
            pk=target_pk, username=username, email=email,
            first_name=source.get("first_name", ""), last_name=source.get("last_name", ""),
            display_name=source.get("display_name", ""), phone=source.get("phone", ""),
            date_joined=database_value(User._meta.get_field("date_joined"), source["date_joined"]),
            role=User.Role.REQUESTER,
            is_walk_in=False, is_staff=False, is_superuser=False,
            is_active=database_value(User._meta.get_field("is_active"), source.get("is_active") or "true"),
            preferred_locale=canonicalize(source.get("preferred_locale")),
            **_source_standing(source),
        )
        user.set_unusable_password()
        user.save(force_insert=True)
        return user

    return allocate_username(source.get("username", "member"), create=create)


def _create_walk_in(source, target_pk):
    date_joined = database_value(User._meta.get_field("date_joined"), source["date_joined"])
    lifecycle = {
        name: database_value(User._meta.get_field(name), source.get(name))
        for name in ("deletion_requested_at", "deletion_purge_after", "purge_started_at", "account_purged_at")
    }
    deleted = bool(lifecycle["deletion_requested_at"] or lifecycle["account_purged_at"])
    if lifecycle["account_purged_at"]:
        from uuid import uuid4
        source = {**source, "username": "deleted_" + uuid4().hex,
                  "first_name": "", "last_name": "", "display_name": "Deleted member", "phone": ""}

    def create(username):
        user = User(
            pk=target_pk,
            username=username,
            email="",
            first_name=source.get("first_name", ""),
            last_name=source.get("last_name", ""),
            display_name=source.get("display_name", ""),
            phone=source.get("phone", ""),
            phone_e164="",
            phone_verified_at=None,
            email_verified_at=None,
            date_joined=date_joined,
            role=User.Role.REQUESTER,
            is_walk_in=True,
            is_staff=False,
            is_superuser=False,
            is_active=not deleted,
            # Phase 8 i18n: a supported source preference travels; anything else follows the space.
            preferred_locale=canonicalize(source.get("preferred_locale")),
            **_source_standing(source),
            **lifecycle,
        )
        user.set_unusable_password()
        user.save(force_insert=True)
        return user

    return allocate_username(source.get("username", "member"), create=create)
