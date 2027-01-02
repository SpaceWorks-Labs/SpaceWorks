"""Frozen step for accounts 0076: a password that a manager saw or chose ends with the upgrade (decision 2292).

Which accounts, read from the audit log (the only lasting trace of who set a password):

* Before 1.0.0 a manager's reset showed them the new password (``user.password_reset`` without
  ``by_superadmin``), and a manager could type the password of an account they created (``staff.created``).
* The owner has replaced it when they completed an e-mailed reset at an address the account already had, or
  when the platform administrator set a new one.
* A later ``user.password_changed`` counts only for an account created by the manager who set its password.
  On any other account the log cannot tell the owner from whoever knew that password, so it ends (safe side).

Historical models only. Running it again finds the row this step wrote, or no usable password, and stops.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import is_password_usable, make_password
from django.db.models import Q
from django.utils import timezone
from django.utils.crypto import get_random_string

from apps.accounts.unification_audit import record_password_ended

from ._0050_conversion import _blacklist, _objects

MODELS = (
    "accounts.User", "accounts.DeviceGrant", "accounts.DeviceRefreshFamily", "accounts.DeviceRefreshToken",
    "accounts.KnownDevice", "accounts.SecurityAlert", "apiclients.PersonalAccessToken", "apiclients.OAuthConsent",
    "integrations.PushDevice", "token_blacklist.OutstandingToken", "token_blacklist.BlacklistedToken",
    "sessions.Session", "audit.AuditLog", "audit.AuditMacKey",
)
ENDED, ENDED_ASK_ADMIN = "upgrade.manager_password", "upgrade.manager_password_ask_admin"
ADMIN_RESETS = {"superadmin.break_glass_space_manager_password_reset"}
# A way in that was added while someone else knew the password: only the platform administrator can judge it.
NEW_WAYS_IN = {"auth.email_changed", "member.phone_verified", "auth.social_identity_linked",
               "auth.passkey_registered", "auth.hosted_idp_linked"}
ACTIONS = {"staff.created", "user.password_reset", "user.password_reset_via_email", "user.password_changed",
           "account.credentials_revoked", *ADMIN_RESETS, *NEW_WAYS_IN}


def end_manager_passwords(apps, schema_editor):
    alias = schema_editor.connection.alias
    models = {label: apps.get_model(label) for label in MODELS}
    ended, ask_admin, kept = [], [], []
    for user, new_ways in _selected(models, alias):
        if _is_superadmin(user) and not _another_superadmin_works(models, alias, user):
            kept.append(user.pk)
            continue
        _end_password(models, alias, user, new_ways)
        ended.append(user.pk)
        if new_ways or not user.email:
            ask_admin.append(user.pk)
    _end_sessions(models, alias, ended)
    if ended:
        print(f"\n  {len(ended)} password(s) ended; each person sets a new one with Forgot password: user_id={ended}")
        print("  If this server cannot send mail, help every one of them.")
    if ask_admin:
        print(f"  NOTICE help these accounts yourself (no address, or a new way to sign in): user_id={ask_admin}")
    if kept:
        print(f"  WARNING change this password now, it is the only working platform administrator: user_id={kept}")


def _selected(models, alias):
    logs = _objects(models, "audit.AuditLog", alias).filter(target_type="accounts.user")
    set_by_manager = logs.filter(Q(action="staff.created") | Q(action="user.password_reset"))
    ids = {int(value) for value in set_by_manager.values_list("target_id", flat=True).distinct() if value.isdigit()}
    admins = set(_objects(models, "accounts.User", alias).filter(
        Q(is_superuser=True) | Q(role="superadmin")).values_list("pk", flat=True))
    users = _objects(models, "accounts.User", alias).select_for_update().filter(
        pk__in=ids, account_kind__in=("member", "platform"), is_walk_in=False)
    people = [user for user in users.order_by("pk") if user.password and is_password_usable(user.password)]
    # One pass over the log for everybody: it has no index on the target.
    history = {str(user.pk): [] for user in people}
    rows = logs.filter(target_id__in=list(history), action__in=ACTIONS).order_by("pk")
    for target, *row in rows.values_list("target_id", "action", "actor_id", "meta").iterator():
        history[target].append(row)
    for user in people:
        known, new_ways = _known_to_a_manager(history[str(user.pk)], admins)
        if known:
            yield user, new_ways


def _known_to_a_manager(rows, admins):
    """(does a manager know the stored password, which new ways to sign in came after)."""
    creator, setter, new_ways = None, None, set()
    for action, actor, meta in rows:
        meta = meta if isinstance(meta, dict) else {}
        if action == "staff.created" and actor not in admins:
            creator = setter = actor or 0
        elif action == "user.password_reset" and not meta.get("by_superadmin"):
            setter = actor or 0
        elif (action == "user.password_reset" or action in ADMIN_RESETS
              or (action == "account.credentials_revoked" and meta.get("reason") in {ENDED, ENDED_ASK_ADMIN})
              or (action == "user.password_reset_via_email" and "auth.email_changed" not in new_ways)
              or (action == "user.password_changed" and setter is not None and setter == creator)):
            # Replaced. From here the account is in its owner's use, so a later reset is not "their own creation".
            creator, setter, new_ways = None, None, set()
        elif action in NEW_WAYS_IN and setter is not None and setter != creator:
            new_ways.add(action)
    return setter is not None, new_ways


def _is_superadmin(user):
    return user.is_superuser or user.role == "superadmin"


def _another_superadmin_works(models, alias, user):
    others = _objects(models, "accounts.User", alias).filter(
        Q(is_superuser=True) | Q(role="superadmin"), is_active=True, access_status="active").exclude(pk=user.pk)
    return any(value and is_password_usable(value) for value in others.values_list("password", flat=True))


def _end_password(models, alias, user, new_ways):
    _objects(models, "accounts.User", alias).filter(pk=user.pk).update(
        password=make_password(None), must_change_password=False, credential_generation=user.credential_generation + 1)
    ask = new_ways or not user.email
    record_password_ended(user.pk, reason=ENDED_ASK_ADMIN if ask else ENDED, models=models, alias=alias)
    if user.email and "auth.email_changed" not in new_ways:
        now = timezone.now()
        # The ordinary "your password was changed" mail; the alert worker sends it once the server runs.
        _objects(models, "accounts.SecurityAlert", alias).create(
            user_id=user.pk, kind="password_changed", nonce_digest="p" + get_random_string(62, "0123456789abcdef"),
            sent_at=now, expires_at=now + timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS))


def _end_sessions(models, alias, user_ids):
    from django.contrib.sessions.backends.db import SessionStore

    if not user_ids:
        return
    now, decoder, wanted = timezone.now(), SessionStore(), {str(pk) for pk in user_ids}
    sessions = _objects(models, "sessions.Session", alias)
    for key, data in sessions.filter(expire_date__gt=now).values_list("session_key", "session_data").iterator():
        if str(decoder.decode(data).get("_auth_user_id", "")) in wanted:
            sessions.filter(session_key=key).delete()
    _blacklist(models, alias, _objects(models, "token_blacklist.OutstandingToken", alias).filter(
        user_id__in=user_ids), now)
    _objects(models, "accounts.DeviceRefreshToken", alias).filter(
        family__user_id__in=user_ids, blacklisted_at__isnull=True).update(blacklisted_at=now)
    for label in ("accounts.DeviceRefreshFamily", "accounts.KnownDevice", "apiclients.PersonalAccessToken"):
        _objects(models, label, alias).filter(user_id__in=user_ids, revoked_at__isnull=True).update(revoked_at=now)
    _objects(models, "accounts.DeviceGrant", alias).filter(user_id__in=user_ids, status="active").update(
        status="revoked", revoked_at=now)
    _objects(models, "integrations.PushDevice", alias).filter(user_id__in=user_ids, active=True).update(
        active=False, invalidated_at=now)
    _objects(models, "apiclients.OAuthConsent", alias).filter(user_id__in=user_ids).delete()
