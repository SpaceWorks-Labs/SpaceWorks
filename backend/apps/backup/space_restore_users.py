"""Accounts across a per-space restore: never touched, never resurrected (#111 Q5).

Archived rows keep pointing at the same account ids. An account row that no longer exists
is re-attributed to the space's anonymous principal. An account deleted since the
restore point (its tenant data already scrubbed) is scrubbed again in this space, so the
restore cannot bring its personal data back. An account merged since then (#128 C-17) is
followed to its survivor (``space_restore_merges``): a merge is never undone and a shell is
never re-activated.
"""

from functools import lru_cache

from apps.accounts.models import User

from .space_restore_merges import MergeFollow
from .space_restore_ties import PRESENTATION, TIED


@lru_cache(maxsize=None)
def user_fk_names(model):
    return tuple(
        field.name for field in model._meta.concrete_fields
        if field.is_relation and field.related_model is User
    )


class UserRemap:
    def __init__(self, makerspace, archive=None, *, read_only=False):
        self.makerspace = makerspace
        self.read_only = read_only
        self.referenced = set()
        self.reattributed = 0
        self.merges = MergeFollow(archive)
        self._known = {}
        self._anonymous = None

    @property
    def followed_merges(self):
        return self.merges.followed

    def remap(self, model, record):
        names = user_fk_names(model)
        if not names:
            return record
        fields = dict(record["fields"])
        for name in names:
            value = fields.get(name)
            if value in (None, ""):
                continue
            source = int(value)
            user_id = self.merges.survivor(source)
            if user_id != source or (model._meta.label, name) in TIED or model._meta.label == PRESENTATION:
                user_id = self.merges.resolve(model, name, fields, source, user_id, record["pk"])
            if self._exists(user_id):
                self.referenced.add(user_id)
                fields[name] = user_id
                continue
            fields[name] = self._anonymous_id()
            self.reattributed += 1
        return {**record, "fields": fields}

    def _exists(self, user_id):
        if user_id not in self._known:
            self._known[user_id] = User.objects.filter(pk=user_id).exists()
        return self._known[user_id]

    def _anonymous_id(self):
        if self.read_only:  # the preview never creates the account
            return self.makerspace.anonymous_requester_id or 0
        if self._anonymous is None:
            from apps.makerspaces.anonymous_requesters import get_or_create_anonymous_requester
            self._anonymous = get_or_create_anonymous_requester(self.makerspace).pk
        return self._anonymous


def rescrub_deleted_accounts(makerspace, user_ids):
    """Re-run the tenant scrub for every account already erased here that the restored rows name, by id or only by an
    e-mail address it had confirmed (aud-security-3-r4 F1)."""
    from django.db.models import Q

    from apps.accounts.account_purge import deleted_username
    from apps.accounts.account_purge_scrub import scrub_tenant
    from apps.accounts.address_ownership import OwnAddresses
    from apps.accounts.address_records import left_addresses_in

    user_ids = set(user_ids) | {int(pk) for pk in left_addresses_in(makerspace.pk)}
    erased = User.objects.filter(pk__in=user_ids, deletion_requested_at__isnull=False).filter(
        Q(account_purged_at__isnull=False)
        | Q(accountpurgeprogress__makerspace=makerspace, accountpurgeprogress__done_at__isnull=False)
    ).distinct().order_by("pk")
    count = 0
    for user in erased:
        scrub_tenant(user, makerspace.pk, username=deleted_username(user), own=OwnAddresses(user))
        count += 1
    return count
