"""An unrelated partial save leaves verification tied to the persisted identity."""

import pytest
from django.utils import timezone

from apps.accounts.models import User


@pytest.mark.django_db
@pytest.mark.parametrize("field,verified_field,old,new", [
    ("email", "email_verified_at", "old@example.test", "new@example.test"),
    ("phone_e164", "phone_verified_at", "+12025550123", "+12025550124"),
])
def test_partial_save_only_resets_verification_when_the_identity_is_written(field, verified_field, old, new):
    stamp = timezone.now()
    user = User.objects.create_user(username="partial-save", **{field: old, verified_field: stamp})
    setattr(user, field, new)
    user.display_name = "Changed name"
    user.save(update_fields=["display_name"])

    stored = User.objects.get(pk=user.pk)
    assert (getattr(stored, field), getattr(stored, verified_field)) == (old, stamp)

    user.save(update_fields=[field])
    stored.refresh_from_db()
    assert (getattr(stored, field), getattr(stored, verified_field)) == (new, None)
