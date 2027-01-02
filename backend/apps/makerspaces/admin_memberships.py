from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.accounts.admin_pii_masking import PiiMaskingAdminMixin
from apps.accounts.pii_presentation import person_pii_visible
from apps.makerspaces.models import (
    MakerspaceMembership,
    MemberCard,
    MakerspaceWaiver,
    AccountProfile,
    MemberProfile,
    MemberProject,
    MembershipRequest,
)
from config.admin_access import SuperuserOnlyModelAdmin
from django.utils.translation import gettext_lazy


@admin.register(MakerspaceMembership)
class MakerspaceMembershipAdmin(PiiMaskingAdminMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    # Actor snapshots carry a staff member's display name (#114: staff are masked too).
    pii_extra_fields = (
        "verified_actor_snapshot", "activated_actor_snapshot",
        "revoked_actor_snapshot", "witnessed_actor_snapshot", "revocation_reason",
    )

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "role":
            kwargs["choices"] = [("custom", "Member")]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        # Staff-track rows change only through the staff-role services (U-B).
        if obj and obj.track == MakerspaceMembership.Track.STAFF:
            return tuple(field.name for field in self.model._meta.fields) + ("additional_role_names",)
        return super().get_readonly_fields(request, obj)

    def has_change_permission(self, request, obj=None):
        if obj and obj.track == MakerspaceMembership.Track.STAFF and request.method not in {"GET", "HEAD"}:
            return False
        return super().has_change_permission(request, obj)
    list_display = ("user", "makerspace", "role", "created_at")
    list_filter = ("makerspace", "role")
    search_fields = ("user__username", "user__email")
    readonly_fields = (
        # Whose membership it is and whether it runs change through the member services: an account joins
        # only when its owner accepts (decision 2255).
        "user", "makerspace", "status",
        "assigned_role", "additional_role_names",  # Written by role_membership_writes.
        "can_refer", "can_verify", "verified_at", "verified_by", "verified_actor_snapshot",
        "activated_actor_snapshot", "revoked_actor_snapshot",
        "waiver_accepted_at", "waiver_version_accepted", "accepted_waiver",
        "witnessed_at", "witnessed_waiver_version", "witnessed_waiver",
        "witnessed_by", "witnessed_actor_snapshot", "created_at",
    )

    @admin.display(description=gettext_lazy("Additional roles"))
    def additional_role_names(self, obj):
        from apps.accounts.rbac_roles import membership_roles

        return ", ".join(role.name for role in membership_roles(obj)[1:]) or "—"


class _NoDirectDeleteAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(MakerspaceWaiver)
class MakerspaceWaiverAdmin(_NoDirectDeleteAdmin):
    list_display = ("makerspace", "version", "is_active", "created_at", "superseded_at")
    readonly_fields = ("makerspace", "body", "version", "is_active", "created_by", "created_at", "superseded_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)


@admin.register(MembershipRequest)
class MembershipRequestAdmin(PiiMaskingAdminMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    pii_extra_fields = ("invite_email", "changes_note", "decision_note", "hold_note")
    list_display = ("makerspace", "kind", "state", "user", "invite_email", "created_at")
    readonly_fields = tuple(field.name for field in MembershipRequest._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)


# What a person writes about themselves. Readable here as far as others can read it, else with a window on the person.
_OWN_WORDS = ("avatar_key", "bio", "domains", "education", "github_username", "headline", "institution", "interests",
              "languages", "links", "skills")
_SECTIONS = ("show_status", "show_about", "show_experience", "show_education", "show_projects", "show_skills",
             "show_links", "show_interests")


@admin.register(AccountProfile)
class AccountProfileAdmin(PiiMaskingAdminMixin, _NoDirectDeleteAdmin):
    """Read-only global profile (decision 305): a person's own words, visible here for reports only."""

    pii_extra_fields = (*_OWN_WORDS, "status_note")
    pii_person_path = "user__"

    def pii_row_visible(self, viewer, obj):
        shared = obj.is_visible and all(getattr(obj, section) for section in _SECTIONS)
        return shared or person_pii_visible(viewer, obj.user)

    list_display = ("user", "is_visible", "public_visible", "updated_at")
    list_filter = ("is_visible", "public_visible")
    search_fields = ("user__username", "user__display_name")
    readonly_fields = tuple(field.name for field in AccountProfile._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)


@admin.register(MemberProfile)
class MemberProfileAdmin(PiiMaskingAdminMixin, _NoDirectDeleteAdmin):
    """Read-only. A profile is the member's own writing, editable only by them.

    A superadmin needs to be able to SEE one — to answer a report about its content —
    but editing someone's self-description from the platform console would put words in
    their mouth. Removing it is the member's action or a `membership` purge.
    """

    pii_extra_fields = _OWN_WORDS
    list_select_related = ("membership__user",)

    def pii_row_visible(self, viewer, obj):
        return obj.is_visible or person_pii_visible(viewer, obj.membership.user)

    list_display = ("membership", "is_visible", "github_username", "updated_at")
    list_filter = ("is_visible",)
    readonly_fields = tuple(field.name for field in MemberProfile._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)


@admin.register(MemberProject)
class MemberProjectAdmin(PiiMaskingAdminMixin, _NoDirectDeleteAdmin):
    pii_extra_fields = ("description", "image_key", "links", "subtitle", "tags", "title")
    list_select_related = ("profile__membership__user",)

    def pii_row_visible(self, viewer, obj):
        shared = obj.public_visible and obj.profile.is_visible
        return shared or person_pii_visible(viewer, obj.profile.membership.user)

    list_display = ("title", "profile", "position", "updated_at")
    readonly_fields = tuple(field.name for field in MemberProject._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)


@admin.register(MemberCard)
class MemberCardAdmin(PiiMaskingAdminMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    """Read-only: issue/reissue/revoke are staff-console actions routed through the
    member-card services, and the photo is a private object with no admin preview."""

    list_display = ("makerspace", "card_number", "membership", "issued_at", "revoked_at", "print_count")
    list_filter = ("makerspace", ("revoked_at", admin.EmptyFieldListFilter))
    readonly_fields = tuple(field.name for field in MemberCard._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD") and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False
