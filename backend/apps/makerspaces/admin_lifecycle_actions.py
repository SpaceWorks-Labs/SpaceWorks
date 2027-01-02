"""The /control/ lifecycle actions on a makerspace: archive, unarchive, purge.

Split out of `admin.py` (which sat at the 300-line ceiling) unchanged. Every action
routes through `apps.makerspaces.lifecycle` -- the single lifecycle source -- and never
writes `archived_at` itself.
"""

from django.utils.translation import gettext, ngettext
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.utils import unquote
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.template.response import TemplateResponse

from apps.makerspaces.models import MakerspaceArchiveRequest
from django.utils.translation import gettext_lazy


def visible_archive_impacts(makerspaces):
    from apps.backup.offsite_retention import copies_out_of_reach
    from apps.makerspaces import lifecycle
    from apps.tenant_migration.aborted_import_purge import notice_lines
    from apps.tenant_migration.moved_out_notice import moved_out_lines
    from apps.managed_hosting.purge_hold import hold_lines

    rows = []
    for space in makerspaces:
        moved = moved_out_lines(space)
        hosting = hold_lines(space)
        rows.append({"object": space, "import_lines": notice_lines(space) + moved + hosting, "moved": bool(moved),
                     "hosting": bool(hosting), "copy_lines": [ngettext(
                         "{count} copy lies at a destination that is no longer connected: {destination}. "
                         "The app cannot delete it. It holds the data until you delete it there.",
                         "{count} copies lie at a destination that is no longer connected: {destination}. "
                         "The app cannot delete them. They hold the data until you delete them there.",
                         row["copies"]).format(count=row["copies"], destination=row["destination_name"])
                         for row in copies_out_of_reach(space)],
                     **lifecycle.archive_impact(space)})
    return rows


class MakerspaceLifecycleActionsMixin:
    def delete_view(self, request, object_id, extra_context=None):
        shown = self.get_object(request, unquote(object_id))
        if shown is not None and self.has_delete_permission(request, shown):
            from apps.tenant_migration.moved_out_notice import moved_out_lines
            from apps.managed_hosting.purge_hold import hold_lines
            if moved := moved_out_lines(shown) + hold_lines(shown):
                # Django's own page has no box to confirm a moved space; the purge action has (B07-r8 F1).
                text = gettext('Nothing was deleted. Choose this space in the list and use the action "Purge selected '
                               'archived makerspaces or aborted imports".')
                self.message_user(request, " ".join([*moved, text]), level=messages.WARNING)
                return redirect(f"admin:{self.opts.app_label}_{self.opts.model_name}_changelist")
        if request.method == "POST" and request.POST:
            obj = self.get_object(request, unquote(object_id))
            if obj is not None and self.has_delete_permission(request, obj):
                from apps.integrations.notification_cutover import boundary
                from .lifecycle_authority import require_platform_superadmin
                from .lifecycle_purge import tenant_purge_scope

                require_platform_superadmin(request.user)
                # Discover cross-space references before Django opens its delete transaction.
                with boundary(), tenant_purge_scope(obj.pk) as scope:
                    request._makerspace_admin_purge = scope
                    try:
                        return super().delete_view(request, object_id, extra_context)
                    finally:
                        del request._makerspace_admin_purge
        return super().delete_view(request, object_id, extra_context)

    @admin.action(description=gettext_lazy("Archive selected makerspaces"))
    def archive_makerspaces(self, request, queryset):
        from apps.makerspaces import lifecycle

        makerspaces = list(queryset)
        if "confirm_archive" not in request.POST:
            pending_by_makerspace = {
                archive_request.makerspace_id: archive_request
                for archive_request in MakerspaceArchiveRequest.objects.filter(
                    makerspace__in=makerspaces,
                    status=MakerspaceArchiveRequest.Status.PENDING,
                ).select_related("requested_by")
            }
            context = {
                **self.admin_site.each_context(request),
                "title": gettext("Archive selected makerspaces"),
                "makerspaces": [
                    {
                        "object": makerspace,
                        "pending_archive_request": pending_by_makerspace.get(makerspace.pk),
                        **lifecycle.archive_impact(makerspace),
                    }
                    for makerspace in makerspaces
                ],
                "opts": self.model._meta,
                "action_name": "archive_makerspaces",
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(
                request,
                "admin/makerspaces/archive_confirmation.html",
                context,
            )

        for makerspace in makerspaces:
            try:
                lifecycle.archive(makerspace, request.user)
            except ValidationError as err:
                self.message_user(
                    request,
                    f"{makerspace.name} ({makerspace.slug}): {str(err)}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"Archived makerspace {makerspace.name} ({makerspace.slug}).",
                    level=messages.SUCCESS,
                )

    @admin.action(description=gettext_lazy("Unarchive selected makerspaces"))
    def unarchive_makerspaces(self, request, queryset):
        from apps.makerspaces import lifecycle

        for makerspace in list(queryset):
            try:
                lifecycle.unarchive(makerspace, request.user)
            except ValidationError as err:
                self.message_user(
                    request,
                    f"{makerspace.name} ({makerspace.slug}): {str(err)}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"Unarchived makerspace {makerspace.name} ({makerspace.slug}).",
                    level=messages.SUCCESS,
                )

    @admin.action(description=gettext_lazy("Purge selected archived makerspaces or aborted imports"))
    def purge_makerspaces(self, request, queryset):
        makerspaces = list(queryset.order_by("pk"))
        if "confirm_purge" not in request.POST:
            context = {
                **self.admin_site.each_context(request),
                "title": gettext("Purge selected makerspaces"),
                "queryset": makerspaces,
                "impacts": visible_archive_impacts(makerspaces),
                "opts": self.model._meta,
                "action_name": "purge_makerspaces",
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
            }
            return TemplateResponse(
                request,
                "admin/makerspaces/purge_confirmation.html",
                context,
            )

        from apps.makerspaces import lifecycle

        for makerspace in makerspaces:
            if request.POST.get(f"slug_{makerspace.pk}", "") != makerspace.slug:
                self.message_user(
                    request,
                    f"{makerspace.name} ({makerspace.slug}): slug confirmation did not match",
                    level=messages.ERROR,
                )
                continue

            name = makerspace.name
            slug = makerspace.slug
            try:
                settled = {"confirm_hosting_money": True} if f"hosting_{makerspace.pk}" in request.POST else {}
                lifecycle.purge(makerspace, request.user, confirm_moved=f"moved_{makerspace.pk}" in request.POST,
                                **settled)
            except ValidationError as err:
                self.message_user(
                    request,
                    f"{name} ({slug}): {str(err)}",
                    level=messages.ERROR,
                )
            else:
                self.message_user(
                    request,
                    f"Purged makerspace {name} ({slug}).",
                    level=messages.SUCCESS,
                )
        return None
