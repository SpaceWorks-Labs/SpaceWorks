"""Fail-closed source checks for one-makerspace migration export."""

from dataclasses import dataclass
from datetime import timedelta

from django.apps import apps
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext, ngettext

from apps.backup import storage
from apps.backup.pending_uploads import being_checked
from apps.encryption import services
from apps.encryption.crypto import is_envelope, parse_envelope
from apps.encryption.key_references import reference_to
from apps.encryption.look_alikes import can_be_typed, key_history
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.registry import all_fields
from apps.payments.models import Payment, Refund
from apps.backup.capture_managers import every_row


class SourcePreflightError(RuntimeError):
    """A source migration invariant failed before archive construction."""

    def __init__(self, check, detail):
        self.check = check
        self.detail = detail
        self.code = "source_encryption_off" if check == "encryption_enabled" else "source_preflight_failed"
        super().__init__(f"Source migration preflight failed [{check}]: {detail}")


@dataclass(frozen=True)
class SourcePreflightResult:
    makerspace_id: int
    storage_mode: dict[str, str]
    carried_key_versions: tuple[tuple[int, str], ...]


def check_server_can_move(makerspace):
    """Encryption, keys, broker and storage: asked before a move is requested, approved or paused."""
    if not settings.PII_ENCRYPTION_ENABLED:
        _fail("encryption_enabled", gettext(
            "This server cannot move a space yet, because encryption of personal data is off. Ask the server "
            "operator to turn it on first; the steps are in docs/scoped-pii-encryption.md."
        ))
    keys = _keys_for(makerspace)
    if sum(key.status == key.Status.ACTIVE for key in keys) != 1:
        _fail("exactly_one_active_key", "The makerspace must have exactly one ACTIVE key.")
    _check_brokers([key for key in keys if key.status != key.Status.DISABLED])
    try:
        storage_mode = {
            "private": storage.ensure_versioning_or_quiescence(
                settings.AWS_STORAGE_BUCKET_NAME
            ),
            "public_image": storage.ensure_versioning_or_quiescence(
                settings.PUBLIC_IMAGE_BUCKET
            ),
        }
    except Exception as exc:
        raise SourcePreflightError(
            "storage_mode", "Object-storage consistency could not be determined."
        ) from exc
    if any(mode not in {"versioned", "quiesced"} for mode in storage_mode.values()):
        _fail("storage_mode", "Object storage returned an unsupported consistency mode.")
    _check_uploads_being_checked(makerspace)
    return keys, storage_mode


def _check_uploads_being_checked(makerspace):
    """A move waits for fresh uploads; one stuck for a day does not block it, and the import names it."""
    since = timezone.now() - timedelta(hours=24)
    waiting = sum(rows.filter(created_at__gte=since).count() for rows in being_checked(makerspace.pk))
    if waiting:
        _fail("uploads_being_checked", ngettext(
            "%(count)d upload is still being checked. Try again in a few minutes.",
            "%(count)d uploads are still being checked. Try again in a few minutes.", waiting) % {"count": waiting})


def run_source_preflight(makerspace):
    """Validate that this source can produce a non-degrading migration archive."""
    keys, storage_mode = check_server_can_move(makerspace)
    _check_live_envelopes(makerspace, keys)
    _check_live_checkouts(makerspace)
    check_pending_provider_refunds(makerspace.pk)
    return SourcePreflightResult(
        makerspace_id=makerspace.pk,
        storage_mode=storage_mode,
        carried_key_versions=tuple((key.version, key.status) for key in keys),
    )


def _keys_for(makerspace):
    return list(
        MakerspaceEncryptionKey.objects.filter(makerspace=makerspace).order_by("version")
    )


def _check_live_envelopes(makerspace, keys):
    history = key_history(makerspace.pk)
    for field in all_fields():
        model = apps.get_model(field.model_label)
        tenant_lookup = field.makerspace_path.replace(".", "__")
        rows = every_row(model).filter(**{tenant_lookup: makerspace.pk}).only(
            "pk", field.field_name
        )
        for row in rows.iterator(chunk_size=200):
            raw = row.__dict__.get(field.field_name)
            if not raw:
                continue
            if can_be_typed(field) and (not is_envelope(raw) or history.never_sealed(field, raw)):
                _fail(
                    "live_envelope_versions",
                    f"{field.model_label}.{field.field_name} still holds text that is not encrypted. "
                    f"Run backfill_scoped_pii --makerspace {makerspace.pk} --model {field.model_label}, then try again.",
                )
            try:
                parse_envelope(raw)
            except Exception as exc:
                raise SourcePreflightError(
                    "live_envelope_versions", "A mapped live value is not a valid envelope."
                ) from exc
    for key in keys:
        # The rule every key retirement asks, so append-only history counts as well.
        if key.status == key.Status.DISABLED and reference_to(makerspace.pk, key.version) is not None:
            _fail(
                "disabled_key_live_envelope",
                f"A live envelope declares disabled key version {key.version}.",
            )


def _check_brokers(keys):
    for key in keys:
        try:
            services.broker_for_backend(key.broker_backend).unwrap_dek(
                key.wrapped_dek, key.makerspace_id, key.version
            )
        except Exception as exc:
            raise SourcePreflightError(
                "broker_readiness", f"Key version {key.version} cannot be unwrapped."
            ) from exc


def _check_live_checkouts(makerspace):
    checkout_state = (
        Q(external_order_id__isnull=False)
        | ~Q(checkout_url="")
        | Q(stripe_checkout_session_id__isnull=False)
        | ~Q(stripe_checkout_url="")
    )
    live = Payment.objects.filter(
        makerspace=makerspace,
        status=Payment.Status.PENDING,
    ).filter(
        Q(checkout_state, stripe_checkout_session_expired_at__isnull=True)
        | Q(stripe_payment_intent_id__isnull=False)
    )
    # Provider ids and checkout URLs are intentionally omitted from PORTABLE export.
    # Importing this row would mint a second payable checkout while the source link
    # remained live. The target cannot expire the old page because reconciliation
    # needs the omitted session/order id, so each deployment could see one settlement.
    # This is now the gate that makes carrying pending charges safe at all: a pending
    # row travels only when nothing is in flight at a provider, so the target cannot
    # collect the same debt the source is still able to collect.
    if live.exists():
        _fail("unresolved_live_checkout", "A pending payment has a live payment rail.")


def check_pending_provider_refunds(makerspace_id, *, using="default"):
    if Refund.objects.using(using).filter(
        payment__makerspace_id=makerspace_id,
        status=Refund.Status.PENDING,
        provider__in=(Refund.Provider.STRIPE, Refund.Provider.RAZORPAY),
    ).exists():
        _fail("unresolved_pending_refund", "A provider refund is awaiting settlement.")


def _fail(check, detail):
    raise SourcePreflightError(check, detail)
