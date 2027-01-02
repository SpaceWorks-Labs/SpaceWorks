"""Which account is connected as a minor's guardian, as far as THIS viewer may read member data (decision 2291).

A stranger's account can be connected through a mistyped address, so staff must see whose account it is. The
address follows the member-data rules: blank for staff confined to a unit the guardian is not in. For a platform
superadmin without an open personal-data window `accounts/platform_tenant_pii.py` masks it with the other details.
"""
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.makerspaces.guardian_change import RecordChanged
from apps.makerspaces.guardian_link import account_digests, address_digest, refused_addresses
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.serializers_community import staff_minor_payload


class MinorChangeView(APIView):
    """A change to a minor's record. Made on an older record it answers 409 with the `current` one (screens-07 r4 F1)."""

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if isinstance(exc, RecordChanged):
            response.data["current"], = with_guardian_accounts(self.request.user, exc.profile.makerspace, [exc.profile])
        return response


def with_guardian_accounts(viewer, space, profiles):
    """The staff payload of each profile, with the connected account's address where the viewer may see it, and whether the
    recorded address, or a connected account without a consent, may still be asked."""
    connected = {row.guardian_user_id for row in profiles if row.guardian_user_id is not None}
    readable = set(narrow_user_queryset(User.objects.filter(pk__in=connected), viewer, space.pk, "pk",
                                        rbac.Action.MANAGE_MEMBERS).values_list("pk", flat=True)) if connected else set()
    asked = [row for row in profiles if row.guardian_user_id is not None or row.guardian_email]
    refused = refused_addresses(space, asked) if asked else {}
    rows = []
    for profile in profiles:
        row = staff_minor_payload(profile)
        if profile.guardian_user_id in readable:
            row["guardian_account_email"] = profile.guardian_user.email
        linked = profile.guardian_user_id is not None
        who = account_digests(profile.guardian_user) if linked else {address_digest(profile.guardian_email)}
        row["guardian_refused"] = (not linked or row["consent_state"] == "none") and bool(who & refused.get(profile.pk, set()))
        rows.append(row)
    return rows
