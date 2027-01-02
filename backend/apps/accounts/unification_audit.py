"""The `account.converted` audit row the unification migration writes per staff account.

Kept outside `migrations/` so the audit drift guards see its literal action and metadata
(the same historical-model writer the fixed-roles migration uses; no live event).
"""

from apps.makerspaces.migration_support.fixed_roles_audit import record


def record_conversion(space_id, user_id, *, holds, roles_kept, models, alias):
    return record(space_id, "account.converted", "accounts.user", user_id, models=models, alias=alias,
                  meta={"decision": "converted", "holds": list(holds), "roles_kept": list(roles_kept)})


def record_password_ended(user_id, *, reason, models, alias):
    """The same writer for accounts 0076: the upgrade ended a password a manager had set (decision 2292)."""
    return record(None, "account.credentials_revoked", "accounts.user", user_id, models=models, alias=alias,
                  meta={"reason": reason, "scope": "all"})


def record_ip_rule_upgraded(rule_id, *, rule_action, changed, models, alias):
    """The same writer for accounts 0075: an IP rule saved in IPv4-mapped form starts to work, or is kept off."""
    return record(None, "platform.ip_rule_saved", "accounts.ipaccessrule", rule_id, models=models, alias=alias,
                  meta={"via": "upgrade", "action": rule_action, "created": False, "changed_fields": list(changed)})
