from django.utils.translation import gettext_noop
import uuid

from django.conf import settings
from django.db import models


class DevicePlatform(models.TextChoices):
    APPLE = 'apple', 'Apple'
    ANDROID = 'android', 'Android'


class DeviceEnvironment(models.TextChoices):
    DEVELOPMENT = 'development', 'Development'
    PRODUCTION = 'production', 'Production'


class NativeAppRegistration(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        APPROVED = 'approved', 'Approved'
        REVOKED = 'revoked', 'Revoked'

    makerspace = models.ForeignKey(
        'makerspaces.Makerspace',
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name='native_app_registrations',
    )
    app_id = models.CharField(max_length=255)
    platform = models.CharField(max_length=16, choices=DevicePlatform.choices)
    environment = models.CharField(max_length=16, choices=DeviceEnvironment.choices)
    # Only legacy rows with an empty signer list resolve this label in the env map.
    # New approvals use public app identities stored here; credentials stay encrypted.
    verifier_config_key = models.CharField(max_length=255)
    signing_identities = models.JSONField(db_default=[], default=list, blank=True)
    min_supported_version = models.CharField(max_length=64, null=True, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='approved_native_app_registrations',
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['platform', 'environment'],
                condition=models.Q(makerspace__isnull=True, status='approved'),
                name='uniq_approved_deployment_app',
                violation_error_message='Only one approved deployment app per platform and environment is allowed. Rotate signers on the existing registration, or revoke it before approving its replacement.',
            ),
            models.UniqueConstraint(
                fields=['makerspace', 'app_id', 'platform', 'environment'],
                nulls_distinct=False,
                name='uniq_native_app_registration_scope',
            )
        ]
        indexes = [
            models.Index(
                fields=['platform', 'app_id', 'environment', 'status'],
                name='native_app_lookup_idx',
            )
        ]

    def __str__(self):
        scope = self.makerspace_id or 'global'
        return f'{self.app_id} ({self.platform}/{self.environment}, {scope})'


class DeviceAttestationChallenge(models.Model):
    registration = models.ForeignKey(
        NativeAppRegistration,
        on_delete=models.PROTECT,
        related_name='attestation_challenges',
    )
    platform = models.CharField(max_length=16, choices=DevicePlatform.choices)
    app_id = models.CharField(max_length=255)
    signing_identity = models.CharField(max_length=255)
    signing_identities = models.JSONField(db_default=[], default=list, blank=True)
    environment = models.CharField(max_length=16, choices=DeviceEnvironment.choices)
    challenge_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['expires_at', 'consumed_at'], name='device_challenge_use_idx')]


class DeviceGrant(models.Model):
    class Authority(models.TextChoices):
        MEMBER = 'member', 'Member'
        STAFF = 'staff', 'Staff'
        EVENT = 'event', gettext_noop('Event role')  # #173: a step-up limited to one event's programme routes.

    class Status(models.TextChoices):
        ACTIVE = 'active', 'Active'
        REVOKED = 'revoked', 'Revoked'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    registration = models.ForeignKey(
        NativeAppRegistration,
        on_delete=models.PROTECT,
        related_name='device_grants',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='device_grants',
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    authority = models.CharField(max_length=16, choices=Authority.choices, db_default=Authority.MEMBER, default=Authority.MEMBER)
    # Immutable provenance, including after the tenant/account is retired. This is
    # an identifier snapshot rather than a FK that would block tenant purge.
    staff_makerspace_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    # #173 (L21b): the one event an ``event`` grant may act in; a snapshot, like the staff tenant.
    event_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    credential_generation = models.PositiveIntegerField(db_default=0, default=0, editable=False)
    login_method = models.CharField(max_length=16, blank=True, db_default="", default="", choices=[
        ("password", "Password"), ("phone", "Phone"), ("social", "Social"), ("passkey", "Passkey"),
    ])
    platform = models.CharField(max_length=16, choices=DevicePlatform.choices)
    app_id = models.CharField(max_length=255)
    signing_identity = models.CharField(max_length=255)
    environment = models.CharField(max_length=16, choices=DeviceEnvironment.choices)
    attestation_subject_fingerprint = models.CharField(max_length=64)
    attestation_key_id = models.CharField(max_length=512, null=True, blank=True)
    attestation_public_key = models.TextField(null=True, blank=True)
    attested_at = models.DateTimeField()
    last_used_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['user', 'status'], name='device_grant_user_idx')]
        constraints = [models.CheckConstraint(
            condition=(models.Q(status="revoked") | models.Q(
                authority="member", staff_makerspace_id__isnull=True, event_id__isnull=True,
            # A staff grant is a step-up after ANY primary method (S-B, #62; trigger 0049).
            ) | models.Q(authority="staff", staff_makerspace_id__isnull=False, event_id__isnull=True,
                         login_method__in=("password", "phone", "social", "passkey"))
              # L21b (#173): a native event-role grant names one event and no staff space.
              | models.Q(authority="event", staff_makerspace_id__isnull=True, event_id__isnull=False)),
            name="device_grant_account_context",
        )]


class DeviceRefreshFamily(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    grant = models.ForeignKey(
        DeviceGrant,
        on_delete=models.CASCADE,
        related_name='refresh_families',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='device_refresh_families',
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    reuse_detected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['grant', 'revoked_at'], name='device_family_grant_idx')]


class DeviceRefreshToken(models.Model):
    family = models.ForeignKey(
        DeviceRefreshFamily,
        on_delete=models.CASCADE,
        related_name='tokens',
    )
    jti = models.CharField(max_length=255, unique=True)
    token_fingerprint = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    rotated_at = models.DateTimeField(null=True, blank=True)
    blacklisted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['family', 'rotated_at'], name='device_refresh_family_idx')]
