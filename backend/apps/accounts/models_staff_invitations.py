"""Account-bound initial-password invitations, stored as bearer digests."""

from django.conf import settings
from django.db import models


class StaffInvitation(models.Model):
    # Legacy invitations stay unbound. Never infer ownership from shared email.
    account = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                               null=True, blank=True, related_name="staff_invitations")
    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE)
    email_ciphertext = models.TextField()
    email_hmac = models.CharField(max_length=64, blank=True, default="", db_default="", db_index=True)
    role = models.ForeignKey("makerspaces.MakerspaceRole", on_delete=models.CASCADE)
    granted_actions = models.JSONField(default=list)
    role_snapshot = models.JSONField(db_default=[], default=list)
    machine_scope_snapshot = models.JSONField(db_default=[], default=list)
    machine_ids_snapshot = models.JSONField(db_default=[], default=list)
    #: The inviter's own unit and grouping limits (`makerspaces/staff_limits.py`, 2240); {} = the whole space.
    limits_snapshot = models.JSONField(default=dict, db_default={})
    credential_generation = models.PositiveIntegerField(db_default=0, default=0)
    token_digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True)
    revoked_at = models.DateTimeField(null=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="staff_invitations_created")
    accepted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                    null=True, related_name="staff_invitations_accepted")
    created_at = models.DateTimeField(auto_now_add=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["makerspace", "email_hmac"],
            condition=models.Q(account__isnull=True, accepted_at__isnull=True, revoked_at__isnull=True)
            & ~models.Q(email_hmac=""),
            name="uniq_open_staff_invite_email",
        )]

    @property
    def email(self):
        from apps.encryption.events_admission import require_grant, strict_active
        if strict_active():
            require_grant(tenant_id=self.makerspace_id, account_id=self.account_id)
        from apps.makerspaces.secrets import decrypt_value
        return decrypt_value(self.email_ciphertext)
