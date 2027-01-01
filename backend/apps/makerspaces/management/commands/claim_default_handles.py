from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.public_profile_handles import ensure_default_handle
from apps.operations.sweep_isolation import keep_going


class Command(BaseCommand):
    help = ("Decision 308(c): give every existing personal account without a username handle its username, "
            "when that is a valid, free handle. Idempotent; the rest choose one at their next sign-in.")

    def handle(self, *args, **options):
        accounts = (get_user_model().objects
                    .filter(account_kind="member", retired_at__isnull=True, merged_into__isnull=True, is_walk_in=False,
                            public_handle__isnull=True)  # reverse join: never NOT IN over the nullable user_id
                    .order_by("pk"))
        claimed = skipped = 0
        for user in accounts.iterator():
            if ensure_default_handle(user):
                claimed += 1
            else:
                skipped += 1
        self.stdout.write(self.style.SUCCESS(f"Handles claimed: {claimed}; left to choose at sign-in: {skipped}."))
        # The other one-off of an update: open the missing profiles now, before the rollback checkpoint. Their
        # "your profile is open" notices are not queued here: the hourly sweep does that once no way back to
        # the old release is on offer (decision 2463), because the worker delivers after the checkpoint.
        missing = (get_user_model().objects
                   .filter(account_kind="member", is_active=True, account_profile__isnull=True,
                           retired_at__isnull=True, merged_into__isnull=True, is_walk_in=False)
                   .order_by("pk"))
        for user in missing.iterator():
            with keep_going("profile_open_backfill", user_id=user.pk):
                account_profile_for(user)
