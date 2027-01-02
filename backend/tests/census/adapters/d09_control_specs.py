"""D09 /control/ input specs: one concrete valid and one invalid input per custom or site-level view.

Each spec is read from the view's own source (cited in the comment). ``valid`` is the input the view
acts on; ``invalid`` is the input it must refuse WITHOUT writing. The engine in ``d09_control`` proves
the invalid input against the live view and ties every ``valid`` key to the view module's source, so
a renamed field turns the record red again. A key may not be invented here.

Spec fields: object label (row the URL is about, or None), args(obj) for ``reverse``, valid, invalid,
and options: ``stamp=False`` sends the invalid input WITHOUT recent re-authentication (the refusal is
the re-authentication gate, used where the view has no payload to get wrong), ``anonymous=True``
sends it from a signed-out browser, ``bad_args`` replaces the URL arguments for the invalid case.
"""
from dataclasses import dataclass

UNKNOWN = {"__census_unknown__": "x"}
STRONG = "Census new control 9921!"


@dataclass(frozen=True)
class Spec:
    label: str | None
    args: object
    valid: dict
    invalid: dict
    stamp: bool = True
    anonymous: bool = False
    bad_args: object = None
    note: str = ""
    form_keys: bool = True  # False: the fields are Django's own form contract, not this module's
    modules: tuple = ()  # extra modules whose source names the fields (a form kept beside the view)


def pk(obj):
    return [obj.pk]


def token(obj):
    from django.core import signing
    from apps.backup.operator_notice import SALT
    # The link names an archive id; the view only redirects to its change page, so no row is needed.
    return [signing.dumps({"archive": "1"}, salt=SALT)]


def space_op(obj):
    return [obj.makerspace_id, obj.pk]


def content_type(obj):
    from django.contrib.contenttypes.models import ContentType
    return [ContentType.objects.get_for_model(type(obj)).pk, obj.pk]


NONE = Spec(None, lambda _o: [], {}, UNKNOWN, note="a view that decodes no field: unknown input is ignored")
USER = "accounts.User"
SPACE = "makerspaces.Makerspace"

# View name -> spec. A site-level view absent from this table is the ``NONE`` spec by reverse(name).
SPECS = {
    # admin_pii_access.PiiReasonForm: reason is 10..300 characters.
    "admin:accounts_user_pii_reveal": Spec(USER, pk, {"reason": "census reveal reason"}, {"reason": "short"}),
    # unfold/django AdminPasswordChangeForm: two matching new passwords.
    "admin:auth_user_password_change": Spec(
        USER, pk, {"password1": STRONG, "password2": STRONG}, {"password1": STRONG, "password2": "different"}, form_keys=False),
    "admin:backup_backuparchive_notice": Spec(
        None, token, {}, UNKNOWN, bad_args=lambda _o: ["not-a-signed-token"],
        note="the input is the signed token in the path; a tampered token is refused 403"),
    # admin_deployment._backup_now: a payload-less POST; the refusal is the re-authentication gate.
    "admin:backup_platformbackupsettings_console": Spec(None, lambda _o: [], {}, UNKNOWN, stamp=False),
    # admin_keys._post: action in rotate_*/reencrypt/purge/settings; settings needs 0..365 days.
    "admin:backup_backupkeyfingerprint_keys": Spec(
        None, lambda _o: [], {"action": "settings", "restore_drill_interval_days": "30"},
        {"action": "settings", "restore_drill_interval_days": "9999"}),
    # admin_space_backup._backup_action: action backup_now | restore (+archive_id).
    "admin:makerspaces_makerspace_backup": Spec(SPACE, pk, {"action": "backup_now"}, {"action": "__census_unknown__"}),
    # admin_space_backup.space_restore_view: action confirm (+confirm_slug) | abort.
    "admin:makerspaces_makerspace_space_restore": Spec(
        "backup.MakerspaceRestoreOperation", space_op, {"action": "abort"}, {"action": "__census_unknown__"}),
    # encryption.admin_keys._apply_key_action: an empty action is "Choose an action."
    "admin:makerspaces_makerspace_keys": Spec(SPACE, pk, {"action": "rotate_search_key"}, {"action": ""}),
    # admin_capability_purge: confirm must equal key exactly.
    "admin:makerspaces_makerspace_capability_purge": Spec(
        SPACE, pk, {"key": "events", "confirm": "events"}, {"key": "events", "confirm": "other"}),
    # admin_security.SecurityActionForm: action must be one of ACTIONS.
    "admin:makerspaces_makerspace_security": Spec(
        SPACE, pk, {"action": "open_pii", "reason": "census reason"}, {"action": "__census_unknown__"}),
    # admin_staff_accounts.CreateStaffAccountForm: email + roles.
    "admin:makerspaces_makerspace_create_staff_account": Spec(
        SPACE, pk, {"email": "census-invitee@example.test", "roles": ["inventory_manager"]},
        {"email": "not-an-email"}),
    # admin_request_review._apply_review: accept (no reject key) or reject with a non-blank reason.
    "admin:hardware_requests_hardwarerequest_review": Spec(
        "hardware_requests.HardwareRequest", pk, {"reject": "1", "reason": "census reason"},
        {"reject": "1", "reason": ""}),
    # hosting_requests.create_makerspace_view: path-only; a row that is not accepted is refused.
    "admin:hosting_requests_hostingrequest_create_makerspace": Spec(
        "hosting_requests.HostingRequest", pk, {}, UNKNOWN, stamp=False),
    # inventory.admin_bulk_import: "apply" with no stored preview is "Preview expired".
    "admin:inventory_inventoryproduct_bulk_import": Spec(None, lambda _o: [], {"apply": "1"}, {"apply": "1"}),
    # operations.StocktakeCountAdminForm: counted_quantity >= 0, a condition choice.
    "admin:operations_stocktakesession_count": Spec(
        "operations.StocktakeSession", pk, {"counted_quantity": "1", "condition": "available"},
        {"counted_quantity": "-1", "condition": "__census_invalid__"}, modules=("apps.operations.admin_forms",)),
    # admin_selfhost_move.run_view: action export (+recipient) | discard | download.
    "admin:tenant_migration_selfhostmoverequest_run": Spec(
        "tenant_migration.SelfHostMoveRequest", pk, {"action": "export", "recipient": "age1census"},
        {"action": "__census_unknown__"}),
    # django.contrib.admin.sites.AdminSite.login: username + password.
    "admin:login": Spec(None, lambda _o: [], {"username": "census-control-root", "password": "x"},
                        {"username": "census-control-root", "password": "wrong"}, anonymous=True, form_keys=False),
    # unfold password_change: PasswordChangeForm old_password + new_password1/2.
    "admin:password_change": Spec(
        None, lambda _o: [], {"old_password": "x", "new_password1": STRONG, "new_password2": STRONG},
        {"old_password": "wrong", "new_password1": STRONG, "new_password2": "different"}, form_keys=False),
    # contenttypes.views.shortcut: the two path ids.
    "admin:view_on_site": Spec(USER, content_type, {}, UNKNOWN, bad_args=lambda _o: [0, 0]),
    "admin:autocomplete": Spec(None, lambda _o: [], {}, UNKNOWN, note="read-only GET view: term/app_label are query"),
}
