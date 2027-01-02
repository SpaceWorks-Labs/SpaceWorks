"""D6 full-user/stub row rewriting and stub-linked profile removal."""

from datetime import UTC, datetime
from types import MappingProxyType

from django.apps import apps

from .tenant_dump_errors import TenantDumpClosureRefused
from .object_fields import OBJECT_FIELDS


STUB_SCHEMA_VERSION = 1
STUB_TIMESTAMP = datetime(1970, 1, 1, tzinfo=UTC)


def apply_user_closure(rows, closure):
    result = {label: tuple(values) for label, values in rows.items()}
    stubs = closure.stubbed_user_ids
    rewritten = []
    for source in result.get("accounts.User", ()):
        values = dict(source)
        if source["id"] in stubs:
            values.update(_stub_values(user_ref_from_closure(closure, source["id"])))
        else:
            values.update(
                is_superuser=False,
                is_staff=False,
                role="requester",
                telegram_user_id="",
                deletion_email_ciphertext="",
                deletion_username="",
                is_tenant_dump_stub=False,
            )
            # One account per person: a full row is a person (staff roles are their
            # staff-track rows), so it keeps its password hash like any member; the
            # dump stays sealed to the one-shot recipients (#128 C-18).
        rewritten.append(MappingProxyType(values))
    result["accounts.User"] = tuple(rewritten)
    result["makerspaces.MembershipRequest"] = tuple(
        MappingProxyType({**row, "application_answers": None})
        if row.get("user_id") in stubs
        else row
        for row in result.get("makerspaces.MembershipRequest", ())
    )

    stub_memberships = {
        row["id"]
        for row in result.get("makerspaces.MakerspaceMembership", ())
        if row["user_id"] in stubs
    }
    dropped_profiles = {
        row["id"]
        for row in result.get("makerspaces.MemberProfile", ())
        if row["membership_id"] in stub_memberships
    }
    result["makerspaces.MemberProfile"] = tuple(
        row
        for row in result.get("makerspaces.MemberProfile", ())
        if row["id"] not in dropped_profiles
    )
    result["makerspaces.MemberProject"] = tuple(
        row
        for row in result.get("makerspaces.MemberProject", ())
        if row["profile_id"] not in dropped_profiles
    )
    for label in (
        "makerspaces.MakerspacePublicPageRevisionMember",
        "events.EventPageRevisionMember",
        "organizations.OrganizationPublicPageRevisionMember",
    ):
        if label in result:
            result[label] = tuple(
                MappingProxyType({**row, "profile_id": None})
                if row["profile_id"] in dropped_profiles
                else row
                for row in result[label]
            )
    # Join package: a stub-linked person's answers (and reminder state) never travel, like their application answers.
    for label in ("member_answers.MemberAnswer", "member_answers.MemberDetailsReminder", "forms_quiz.QuizAttempt"):
        if label in result:
            result[label] = tuple(row for row in result[label] if row["membership_id"] not in stub_memberships)
    # Decision 990: a stub-linked person's application files never travel, like their application answers.
    if "makerspaces.MembershipApplicationFile" in result:
        result["makerspaces.MembershipApplicationFile"] = tuple(
            row for row in result["makerspaces.MembershipApplicationFile"] if row["owner_id"] not in stubs)
    # A card outlives its holder's account here; the face on it does not travel without that account.
    for label, holder, people in (("makerspaces.MemberCard", "membership_id", stub_memberships),
                                  ("id_programmes.IdProgrammeCard", "user_id", stubs),
                                  ("events.EventIdCard", "person_id", stubs)):
        if label in result:
            result[label] = tuple(_without_photo(row) if row[holder] in people else row for row in result[label])
    for label in ("makerspaces.ProfileTimelineEntry", "makerspaces.PublicHandle"):
        result[label] = tuple(row for row in result.get(label, ())
                              if row["profile_id"] not in dropped_profiles)
    return result


_NO_PHOTO = {"photo_object_key": "", "photo_content_type": "", "photo_size_bytes": None, "photo_consent_at": None,
             "photo_consent_version": "", "photo_consent_locale": "", "photo_review_state": "none"}


def _without_photo(row):
    return MappingProxyType({**row, **{name: value for name, value in _NO_PHOTO.items() if name in row}})


def excluded_stub_profile_object_keys(before, after):
    """Return dropped stub-profile objects unless another carried row uses the key."""
    fields = {
        "makerspaces.MemberProfile": "avatar_key",
        "makerspaces.MemberProject": "image_key",
        "makerspaces.MembershipApplicationFile": "object_key",
        "makerspaces.MemberCard": "photo_object_key",
        "id_programmes.IdProgrammeCard": "photo_object_key",
        "events.EventIdCard": "photo_object_key",
    }
    removed = set()
    retained = set()
    for label, field in fields.items():
        kept = {row["id"]: row.get(field) for row in after.get(label, ())}
        for row in before.get(label, ()):
            key = row.get(field)
            if key and kept.get(row["id"]) != key:
                removed.add(key)
    for label, rows in after.items():
        model = apps.get_model(label)
        object_names = {
            field.attname
            for field in model._meta.concrete_fields
            if field.name in OBJECT_FIELDS
        }
        retained.update(
            row[name]
            for row in rows
            for name in object_names
            if row.get(name)
        )
    return frozenset(removed - retained)


def user_ref_from_closure(closure, pk):
    for item in (*closure.included, *closure.stubbed, *closure.refused):
        if item["emitted_user_pk"] == pk:
            return item["user_ref"]
    raise TenantDumpClosureRefused(
        "A projected user has no closure entry.", reason_code="unclassified_user"
    )


def _stub_values(ref):
    return {
        "account_kind": "member",
        "staff_makerspace_id": None,
        "retired_at": None,
        # A merged shell becomes a plain stub: the alias is deployment-local.
        "merged_into_id": None,
        "merged_at": None,
        "credential_generation": 0,
        "username": f"__tenant_stub__{ref}",
        "password": f"!tenant-dump-stub-v{STUB_SCHEMA_VERSION}:{ref}",
        "first_name": "",
        "last_name": "",
        "display_name": "",
        "preferred_locale": None,
        "email": "",
        "phone": "",
        "phone_e164": "",
        "email_verified_at": None,
        "phone_verified_at": None,
        "self_registered_at": None,
        "deletion_requested_at": None,
        "deletion_purge_after": None,
        "purge_started_at": None,
        "account_restored_at": None,
        "account_purged_at": None,
        "deletion_email_ciphertext": "",
        "deletion_username": "",
        "last_login": None,
        "date_joined": STUB_TIMESTAMP,
        "telegram_user_id": "",
        "is_superuser": False,
        "is_staff": False,
        "is_active": False,
        "is_walk_in": False,
        "must_change_password": False,
        "access_status": "suspended",
        "restriction_reason": "",
        "role": "requester",
        "is_tenant_dump_stub": True,
    }
