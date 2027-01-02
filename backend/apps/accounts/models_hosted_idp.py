"""Single-use ledger for Supabase/Firebase tokens exchanged for a SpaceWorks session.

Neither hosted service lets this deployment put its own nonce inside the token, so a stolen
token would otherwise be replayable until it expires. Each exchanged token is recorded here by
a SHA-256 digest of its signed header and payload (never the token, and never the signature: ES256 signatures are malleable), unique, in the same transaction as the
sign-in or link it produced; a second exchange of the same token hits the unique constraint and
is refused. Every signature or encoding variant of one signed token is the same row. (Rows written before this
change hashed the signature too; they expire within minutes, so no data migration is needed.) Rows carry no person reference and are swept once the token itself has expired
(`services_challenge_purge`), after which the token is refused on `exp` anyway.
"""

from django.db import models


class HostedIdpConsumedToken(models.Model):
    # `oidc:<slug>`, the same key the provider's `SocialIdentity` rows carry.
    provider = models.CharField(max_length=64)
    token_sha256 = models.CharField(max_length=64, unique=True)
    consumed_at = models.DateTimeField(auto_now_add=True)
    # The token's own `exp` plus clock skew: after this the row protects nothing.
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        verbose_name = "consumed hosted sign-in token"

    def __str__(self):
        return f"{self.provider} {self.token_sha256[:12]}"
