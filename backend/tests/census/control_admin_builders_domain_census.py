"""Control-plane admin family, part 5b: domain-coded builders (singletons, registries, formats).

Imported by ``control_admin_builders_census`` (never directly): it shares that module's helpers.
"""
import uuid

from tests.census.control_admin_builders_census import census_space, member_user, new_space, related_row

def singleton(path):
    """Platform settings rows live at pk=1 (``load()``); the admin and its sync service read that row."""
    def build():
        from django.apps import apps
        model = apps.get_model(path)
        return model._base_manager.filter(pk=1).first() or model._base_manager.create(pk=1)
    return build


def presence_session():
    from apps.presence.models import PresenceSession
    from tests.census.control_admin_http_census import derive_row
    person = member_user()  # CHECK presence_account_matches_member: the account IS the member
    return derive_row(PresenceSession, 0, account=person, member=person)


def _free_day():
    import datetime
    from apps.integrations.models import DailyOtpSmsCounter
    return datetime.date.today() + datetime.timedelta(days=DailyOtpSmsCounter.objects.count() + 1)


def seed_phone_member():
    """A member whose only credential besides the password is a verified phone: switching every sign-in
    method off would strand them, which is exactly what PlatformLoginMethodsForm.clean refuses."""
    from django.utils import timezone
    from apps.accounts.models import User
    person = member_user()
    User.objects.filter(pk=person.pk).update(phone_e164="+15550100123", phone_verified_at=timezone.now())


def _registry_pick(streams=None):
    from apps.integrations.email_templates_registry import REGISTRY
    return next(key for key in REGISTRY if streams is None or key[0] in streams)


def _chat_pair():
    from apps.integrations.chat_templates import chat_entry
    from apps.integrations.chat_templates_catalog import EVENTS
    return next(pair for pair in EVENTS if chat_entry(*pair) is not None)


def _future():
    from datetime import timedelta
    from django.utils import timezone
    return timezone.now() + timedelta(hours=1)


def _event():
    from apps.events.models import Event
    return related_row(Event)


def _machine_type():
    from apps.machines.models import MachineType
    from tests.census.control_admin_http_census import minimal_row
    return minimal_row(MachineType)


def _cidr():
    import random
    return f"198.51.{random.randint(0, 255)}.{random.randint(0, 255)}/32"


def inventory_asset():
    """An asset's product belongs to the asset's own space (the form refuses a cross-space pair)."""
    from apps.inventory.models import InventoryAsset, InventoryProduct
    from tests.census.control_admin_http_census import derive_row
    product = related_row(InventoryProduct)
    return derive_row(InventoryAsset, 0, product=product, makerspace=product.makerspace)


_ASSET = {}


def _asset_product():
    """The add page's product: the one in the same space as the asset row being added."""
    from apps.inventory.models import InventoryAsset
    sample = InventoryAsset.objects.order_by("-pk").first()
    _ASSET["space"] = str(sample.product.makerspace_id) if sample else ""
    return str(sample.product_id) if sample else ""


_QR_TARGET = [900000]


def _qr_target_id():
    """uniq_active_qr_per_target: every QR row targets its own id."""
    _QR_TARGET[0] += 1
    return _QR_TARGET[0]


_WARRANTY = {}


def _warranty_machine():
    from apps.machines.models import Machine
    from tests.census.control_admin_http_census import minimal_row
    _WARRANTY["machine"] = minimal_row(Machine)
    return str(_WARRANTY["machine"].pk)


PRINT_STREAMS = {"printing", "maintenance"}
# Invalid-input seeds: state the form's own clean() needs to have something to refuse.
INVALID_SEEDS = {"accounts.PlatformLoginMethods": seed_phone_member}
# Unique columns whose value has a format: (label, column) -> value for the Nth extra row.
UNIQUE_VALUES = {("accounts.IPAccessRule", "cidr"): lambda n: _cidr(),
                 ("makerspaces.Makerspace", "public_code"): lambda n: uuid.uuid4().hex[:4].upper()}
# Add-form only values (form field -> value or callable) for rules the copied sample row cannot carry.
ADD_PAYLOAD = {
    "backup.BackupDestination": {"new_access_key_id": "AKIACENSUS000001", "new_secret_access_key": "census-secret-621"},
    "makerspaces.Makerspace": {"owner_organization": "",
                               "new_organization_name": lambda: "Census org " + uuid.uuid4().hex[:8]},
    "apiclients.ApiClient": {"allowed_origins": '["https://example.test"]'},
    # The add form asks for the password twice (UserCreationForm).
    "accounts.User": {"password1": "Census add 751 pw!", "password2": "Census add 751 pw!"},
    # CHECK machinetype_builtin_is_global: a typed-in (not built-in) type names its space.
    "machines.MachineType": {"makerspace": lambda: str(census_space().pk), "capability_config": '{"metering_unit": "minutes", "requires_booking": false}'},
    "inventory.InventoryAsset": {"product": _asset_product, "makerspace": lambda: _ASSET["space"],
                               "asset_tag": lambda: "CENSUS-" + uuid.uuid4().hex[:8]},
    # One-to-one host: its own fresh machine, and that machine's own space.
    "warranty.Warranty": {"machine": _warranty_machine, "makerspace": lambda: str(_WARRANTY["machine"].makerspace_id)},
}

BUILDERS = {
    "presence.PresenceSession": presence_session,
    "inventory.InventoryAsset": inventory_asset,
    "accounts.PlatformSocialAuthSettings": singleton("accounts.PlatformSocialAuthSettings"),
    "integrations.PlatformPushSettings": singleton("integrations.PlatformPushSettings"),
    "integrations.PlatformSmsSettings": singleton("integrations.PlatformSmsSettings"),
    "integrations.PlatformWhatsAppSettings": singleton("integrations.PlatformWhatsAppSettings"),
    "backup.DeploymentDatabaseIdentity": singleton("backup.DeploymentDatabaseIdentity"),
}

OVERRIDES = {
    # CHECK pii_grant_expires_after_open and pii_grant_has_scope.
    "accounts.PlatformPiiAccessGrant": {"expires_at": _future, "makerspace": census_space},
    # CHECK event_order_one_owner: an order belongs to an event XOR a series.
    "events.EventOrder": {"event": _event},
    "integrations.DailyOtpSmsCounter": {"day": _free_day},
    # A 3D-printer machine type demands a model in type_payload: use a plain custom type.
    "machines.Machine": {"machine_type": _machine_type},
    # Domain-coded keys: a registered (stream, audience, key) / (feature, event).
    "integrations.EmailTemplate": {"stream": lambda: _registry_pick()[0], "audience": lambda: _registry_pick()[1],
                                   "key": lambda: _registry_pick()[2], "makerspace": new_space},
    "integrations.MachineTypeEmailTemplate": {
        "stream": lambda: _registry_pick(PRINT_STREAMS)[0], "audience": lambda: _registry_pick(PRINT_STREAMS)[1],
        "key": lambda: _registry_pick(PRINT_STREAMS)[2], "machine_type": _machine_type},
    "integrations.ChatTemplate": {"feature": lambda: _chat_pair()[0], "event": lambda: _chat_pair()[1],
                                  "makerspace": new_space},
    "accounts.IPAccessRule": {"cidr": lambda: _cidr()},
    # created_by / started_by are SET_NULL but not blank: a row the form can save names its actor.
    "boxes.QrCode": {"created_by": member_user, "target_id": _qr_target_id},
    "operations.QrPrintBatch": {"created_by": member_user},
    "operations.StocktakeSession": {"started_by": member_user},
    "accounts.NativeAppRegistration": {"platform": "android", "app_id": "com.example.census",
                                       "signing_identities": lambda: ["ab" * 32]},
    "apiclients.ApiClient": {"allowed_origins": ["https://example.test"]},
    "oauth2_provider.Application": {"redirect_uris": "https://example.test/callback"},
}
