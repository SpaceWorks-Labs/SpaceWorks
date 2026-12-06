"""DEEP-UX-3: who the member 360 is about, so the drawer can say whose footprint it shows.

Every viewer the 360 admits (any area action) already sees this person's name in its own area rows, so the
display name and username are shared. Contact and account-standing detail -- email, the restriction reason,
roles, member number -- are member administration and stay with `manage_members` holders.
"""

from rest_framework import serializers

from apps.accounts import rbac


class MemberActivityMembershipSerializer(serializers.Serializer):
    id = serializers.IntegerField(help_text="The roster row (`Members?id=`).")
    status = serializers.CharField()
    joined_at = serializers.DateTimeField(allow_null=True)
    verified = serializers.BooleanField()
    member_number = serializers.IntegerField(allow_null=True, required=False)
    roles = serializers.ListField(child=serializers.CharField(), required=False)


class MemberActivityPersonSerializer(serializers.Serializer):
    display_name = serializers.CharField()
    username = serializers.CharField()
    email = serializers.CharField(required=False, help_text="manage_members holders only.")
    restriction_reason = serializers.CharField(required=False, help_text="manage_members holders only.")
    membership = MemberActivityMembershipSerializer(allow_null=True)


def person_facts(actor, space, user, membership):
    admin = rbac.can(actor, rbac.Action.MANAGE_MEMBERS, space.pk)
    facts = {"display_name": user.display_name or user.get_full_name() or user.username, "username": user.username}
    if admin:
        facts["email"] = user.email or ""
        if user.access_status != "active":
            facts["restriction_reason"] = user.restriction_reason or ""
    if membership is None:
        facts["membership"] = None
        return facts
    facts["membership"] = {
        "id": membership.pk, "status": membership.status,
        "joined_at": membership.activated_at or membership.created_at,
        "verified": membership.verified_at is not None,
    }
    if admin:
        roles = [membership.assigned_role.name] if membership.assigned_role_id else []
        roles += [link.role.name for link in membership.additional_roles.select_related("role")]
        facts["membership"].update(member_number=membership.member_number, roles=roles)
    return facts
