"""One-time notice that a profile is now open by default (decision 303d).

Sent ONCE to each person whose legacy profile was merged without an explicit hide (the merge sets
`AccountProfile.open_notice_pending`). The notice is a member inbox/email intent through the
notification catalogue (translated in the recipient's language, preferences respected), minted in
the person's home space because every envelope is space-scoped; it links to the profile settings.
This sweep also backfills a profile row (and the default handle) for member accounts that have
none yet. It rides the hourly membership sweep, one tenant at a time. After an update it waits
until no way back to the old release is on offer (decision 2463): sending writes rows, and the first
written row ends that offer.
"""
import logging

from django.db import connection
from django.utils.translation import gettext

from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.notification_links import local_link
from apps.integrations.notification_sources import NotificationSource, register_source

logger = logging.getLogger(__name__)

KIND = "members.profile_open"
EVENT = "profile_opened"
BATCH = 200
MAX_PAGES = 5  # per-sweep ceiling: at most MAX_PAGES * BATCH pending rows are attempted per run


def _version(profile):
    return revision(profile.pk, "open-notice-v1")


@safe_adapter
def notify_opened(profile, space):
    def own():  # built in the recipient's language by emit()
        # 549: historical reconfirmation flags no longer control the public card.
        text = gettext("Your public profile is always available when you have a handle. It shows your name, "
                       "avatar, chosen bio and published projects, and eligible public memberships. "
                       "You can edit your bio and choose which projects to publish in your profile settings. "
                       "Minors and restricted or suspended accounts show only their name and avatar.")
        return {"subject": gettext("Your public profile is available"), "text": text,
                "link": local_link(space, "member")}
    return fanout(space=space, feature="members", stream="membership", event=EVENT, kind=KIND,
                  source=profile.pk, version=_version(profile), subject=profile, owner=profile.user,
                  own=own, staff=None, context={})


def eligible(envelope):
    from .models_account_profile import AccountProfile

    profile = AccountProfile.objects.filter(pk=envelope.source_id).first()
    return bool(profile and profile.is_visible and envelope.audience == "requester"
                and profile.user_id == envelope.recipient_id and _version(profile) == envelope.revision)


def register():
    register_source(KIND, NotificationSource(eligible))


def rollback_on_offer():
    """The updater's write guard is armed and nothing has been written since."""
    if connection.vendor != "postgresql":
        return False
    with connection.cursor() as cursor:
        # Never armed (a new installation, or one set up without the updater): there is no such schema.
        cursor.execute("SELECT to_regnamespace('spaceworks_rollback') IS NOT NULL")
        if not cursor.fetchone()[0]:
            return False
        cursor.execute("SELECT has_schema_privilege('spaceworks_rollback', 'USAGE')")
        if not cursor.fetchone()[0]:
            return True  # armed, and this role cannot tell: waiting loses nothing
        cursor.execute("SELECT EXISTS (SELECT 1 FROM spaceworks_rollback.activity)")
        return not cursor.fetchone()[0]


def send_open_notices():
    """Backfill missing profiles, then deliver pending notices. Returns the number sent."""
    from apps.accounts.models import User
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    from .account_profile import account_profile_for
    from .models_account_profile import AccountProfile
    from .profile_images import home_space

    if rollback_on_offer():
        return 0
    for user in User.objects.filter(account_kind="member", is_active=True, account_profile__isnull=True,
                                    merged_into__isnull=True, retired_at__isnull=True)[:BATCH]:
        account_profile_for(user)
    counts, sent, last_pk = {"skipped": 0}, 0, 0
    pending = AccountProfile.objects.filter(open_notice_pending=True, is_visible=True).select_related("user")
    # Rows that cannot progress (no home space, a failing adapter) stay pending, so walk past them in
    # pk-ordered pages instead of re-reading the same first BATCH rows every run.
    for _ in range(MAX_PAGES):
        page = list(pending.filter(pk__gt=last_pk).order_by("pk")[:BATCH])
        for profile in page:
            space = home_space(profile.user)
            if space is None:
                continue
            with (keep_going("profile_open_notice", profile_id=profile.pk),
                  fanout_tenant_write(space.pk, operation="profile_open_notice", counts=counts) as go):
                if not go:
                    continue
                if notify_opened(profile, space) is None:
                    logger.warning("profile_open_notice_retry", extra={"profile_id": profile.pk, "makerspace_id": space.pk})
                    continue
                AccountProfile.objects.filter(pk=profile.pk).update(open_notice_pending=False)
                sent += 1
        if len(page) < BATCH:
            break
        last_pk = page[-1].pk
    return sent
