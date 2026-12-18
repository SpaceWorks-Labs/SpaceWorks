from django.utils.translation import gettext
from dataclasses import dataclass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.crypto import get_random_string
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.principal_guards import refuse_anonymous_requester_credential
from apps.accounts.staff_identity import has_elevated_authority, is_person
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.servability import servable_queryset


@dataclass(frozen=True)
class PasswordResetResult:
    user: User
    temporary_password: str


def reset_user_password(actor, target_pk, password=None, data=None):
    is_superadmin = actor.is_superuser or actor.role == User.Role.SUPERADMIN
    target = _target_for_reset(actor, target_pk, is_superadmin)
    if not is_person(target):
        raise PermissionDenied(gettext("Only a personal account's password is reset here."))
    # One account per person (#66): Space Managers no longer set staff passwords. A person
    # holding staff roles or other elevated authority resets their own password; only the
    # superadmin may reset it for them.
    if not is_superadmin and has_elevated_authority(target):
        raise PermissionDenied(gettext("This person holds staff authority. They reset their own password "
                               "(Forgot password), or the platform administrator resets it."))
    if target.is_superuser or target.role == User.Role.SUPERADMIN:
        raise PermissionDenied(gettext("Cannot reset a superadmin's password here."))
    refuse_anonymous_requester_credential(target)
    # A walk-in is a person record staff typed at the counter, not an account, and this
    # service HANDS BACK a usable temporary password -- so without this it is a one-click
    # way to turn one into a login, available to any space manager in the makerspace and
    # strictly easier than the forgot-password route the `is_walk_in` flag was added to
    # close. Refused in the shared service rather than the view, because the Django admin
    # action calls it too and a check in one place would leave the other open. Turning a
    # walk-in into an account is a `MANAGE_MAKERSPACE` decision about identity, not a
    # password operation; the person should sign up and be invited.
    if target.is_walk_in:
        raise PermissionDenied(
            gettext("This is a walk-in record, not an account. It has no password to reset.")
        )

    audit_spaces = _reset_audit_spaces(actor, target, is_superadmin)

    if data is not None:
        from apps.admin_api.serializers_users import ResetPasswordRequestSerializer

        serializer = ResetPasswordRequestSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        password = serializer.validated_data.get("password")

    temporary_password = _validated_or_generated_password(password, target)
    with transaction.atomic():
        lock_makerspaces((space.pk for space in audit_spaces), role="write")
        # Close the stale-read interleaving where the walk-in migration marks this
        # user after the check above but before this password write.
        target = User.objects.select_for_update().get(pk=target.pk)
        refuse_anonymous_requester_credential(target)
        if target.is_walk_in:
            raise PermissionDenied(
                gettext("This is a walk-in record, not an account. It has no password to reset.")
            )
        target.set_password(temporary_password)
        target.must_change_password = True
        target.save(update_fields=["password", "must_change_password"])

        meta = {"by_superadmin": is_superadmin}
        if is_superadmin:
            audit.record(actor, "user.password_reset", target=target, meta=meta)
        for space in audit_spaces:
            audit.record(actor, "user.password_reset", makerspace=space, target=target, meta=meta)

    from apps.accounts.services_tokens import blacklist_outstanding_tokens
    blacklist_outstanding_tokens(target)
    from apps.accounts import security_alerts
    security_alerts.password_changed(target)  # S-B: the person learns their password was set
    return PasswordResetResult(user=target, temporary_password=temporary_password)


def _target_for_reset(actor, pk, is_superadmin):
    if is_superadmin:
        return get_object_or_404(User, pk=pk)
    scope = rbac.makerspaces_for_action(actor, rbac.Action.MANAGE_MAKERSPACE)
    if not scope:
        # 593/1069: staff standing (IsActiveStaff) without the action anywhere is 403, not a 404.
        raise PermissionDenied()
    base = User.objects.all()
    if scope is not rbac.ALL:
        base = base.filter(makerspace_memberships__makerspace_id__in=scope).distinct()
    return get_object_or_404(base, pk=pk)


def _reset_audit_spaces(actor, target, is_superadmin):
    if is_superadmin:
        ids = MakerspaceMembership.all_tracks.filter(user=target).values("makerspace_id")
        return list(servable_queryset().filter(pk__in=ids).order_by("pk"))
    memberships = list(MakerspaceMembership.objects.filter(user=target).select_related("makerspace"))
    if not memberships:
        raise PermissionDenied(gettext("You can only reset staff in your makerspaces."))
    scope = rbac.makerspaces_for_action(actor, rbac.Action.MANAGE_MAKERSPACE)
    if scope is not rbac.ALL:
        target_ms = {membership.makerspace_id for membership in memberships}
        if not target_ms.issubset(scope):
            raise PermissionDenied(
                gettext("This user also belongs to a makerspace outside your authority.")
            )
    for membership in memberships:
        if rbac.can(
            target, rbac.Action.MANAGE_MAKERSPACE, membership.makerspace_id
        ):
            raise PermissionDenied(gettext("Cannot reset another Space Manager's password."))
    return [membership.makerspace for membership in memberships]


def _validated_or_generated_password(password, target):
    if password:
        try:
            validate_password(password, user=target)
        except DjangoValidationError as exc:
            raise ValidationError({"password": list(exc.messages)}) from exc
        return password
    for _ in range(5):
        candidate = get_random_string(12)
        try:
            validate_password(candidate, user=target)
            return candidate
        except DjangoValidationError:
            continue
    return get_random_string(16)
