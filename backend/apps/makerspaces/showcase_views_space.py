"""Space skills directory and projects gallery: member reads and staff moderation (decisions 978-982).

Member routes need an active membership of the path space AND `membership.showcase` (404 when off).
Staff routes (`admin/makerspaces/<id>/showcase/...`) need `manage_members`, the same switch, and respect
member unit scope: a scoped actor sees and moderates only members in scope, anything else is a 404.
"""

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import MANAGE, staff_space
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import member_unit_scope as unit_scope
from apps.makerspaces.membership_features import require_membership_feature
from apps.presence.guard import MemberPresenceRequired
from rest_framework.exceptions import ValidationError

from . import showcase_directory as directory
from .member_activity_service import active_membership
from .models import AccountProject, MakerspaceMembership
from .models_account_profile import PROJECT_STATUS_KEYS
from .models_showcase import ShowcaseHide
from .showcase_projects import project_page_payload
from .showcase_serializers import (
    ShowcaseHideRequestSerializer, ShowcaseHideSerializer, ShowcaseProjectPageSerializer, SkillDirectorySerializer,
    SkillSuggestionsSerializer,
)
from apps.constants import PRIVATE_NO_STORE_HEADERS

TAG = "Member showcase"
ADMIN_TAG = "Admin showcase"
ERRORS = {
    401: OpenApiResponse(description="Authentication required."),
    403: OpenApiResponse(ErrorSerializer, description="An active membership (or the staff action) is required."),
    404: OpenApiResponse(ErrorSerializer, description="Not found, or the showcase switch is off."),
}


class ShowcaseMemberView(APIView):
    permission_classes = [IsAuthenticated]

    def membership(self, request, makerspace_id):
        membership = active_membership(request.user, makerspace_id)
        if membership is None:
            raise MemberPresenceRequired()
        require_membership_feature(membership.makerspace, "showcase")
        return membership

    def paged(self, request, rows, serializer, **extra):
        paginator = PageNumberPagination()
        paginator.page_size = directory.PAGE_SIZE
        page = paginator.paginate_queryset(rows, request, view=self)
        response = paginator.get_paginated_response(serializer(page))
        response.data.update(extra)
        return response


def _level(request):
    raw = request.query_params.get("level")
    if raw in (None, ""):
        return None
    if raw not in ("1", "2", "3"):
        raise ValidationError({"level": gettext("Use 1, 2 or 3.")})
    return int(raw)


_Q = OpenApiParameter("q", str, description="Skill or person name.")


class SkillDirectoryView(ShowcaseMemberView):
    @extend_schema(tags=[TAG], summary="Find members by their self-declared skills",
                   parameters=[_Q, OpenApiParameter("skill", str), OpenApiParameter("level", int),
                               OpenApiParameter("page", int)],
                   request=None, responses={200: SkillDirectorySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        membership = self.membership(request, makerspace_id)
        rows, facets = directory.directory(
            membership.makerspace, q=request.query_params.get("q", "")[:60],
            skill=request.query_params.get("skill", "")[:60], level=_level(request))
        return self.paged(request, rows, directory.page_payload, facets=facets)


class SkillSuggestionsView(ShowcaseMemberView):
    @extend_schema(tags=[TAG], summary="Skill names other members here already use",
                   parameters=[_Q], request=None, responses={200: SkillSuggestionsSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        membership = self.membership(request, makerspace_id)
        return Response({"results": directory.suggestions(membership.makerspace, request.query_params.get("q", "")[:60])})


class SpaceProjectGalleryView(ShowcaseMemberView):
    @extend_schema(tags=[TAG], summary="Browse the projects of this space's members",
                   parameters=[_Q, OpenApiParameter("tag", str, description="Exact project tag."),
                               OpenApiParameter("status", str),
                               OpenApiParameter("page", int)],
                   request=None, responses={200: ShowcaseProjectPageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        membership = self.membership(request, makerspace_id)
        status = request.query_params.get("status", "")
        if status and status not in PROJECT_STATUS_KEYS:
            raise ValidationError({"status": gettext("Unknown status.")})
        rows = directory.gallery_filter(
            directory.gallery_queryset(membership.makerspace), q=request.query_params.get("q", "")[:100],
            tag=request.query_params.get("tag", "")[:30], status=status)
        return self.paged(request, rows, lambda page: project_page_payload(page, audience="member", viewer=request.user))


# --- staff -------------------------------------------------------------------------------------------------

def _space(request, makerspace_id):
    return staff_space(request.user, makerspace_id, "showcase", MANAGE)


def _scoped_memberships(request, space):
    return unit_scope.narrow_memberships(
        MakerspaceMembership.objects.filter(makerspace=space, status="active", user__is_active=True),
        request.user, space.pk, MANAGE).select_related("user", "user__account_profile")


class AdminSkillListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[ADMIN_TAG], summary="Members' skills in this space, hidden ones included",
                   parameters=[_Q, OpenApiParameter("page", int)], request=None,
                   responses={200: SkillDirectorySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        rows, facets = directory.directory(space, q=request.query_params.get("q", "")[:60], include_hidden=True,
                                           memberships=_scoped_memberships(request, space))
        paginator = PageNumberPagination()
        paginator.page_size = directory.PAGE_SIZE
        page = paginator.paginate_queryset(rows, request, view=self)
        response = paginator.get_paginated_response(directory.page_payload(page))
        response.data["facets"] = facets
        return response


class AdminProjectListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[ADMIN_TAG], summary="Published projects of this space's members, hidden ones included",
                   parameters=[_Q, OpenApiParameter("page", int)], request=None,
                   responses={200: ShowcaseProjectPageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        rows = directory.gallery_filter(directory.gallery_queryset(space, include_hidden=True),
                                        q=request.query_params.get("q", "")[:100])
        allowed = unit_scope.allowed_user_ids(request.user, space.pk, MANAGE)
        if allowed is not None:
            rows = rows.filter(Q(profile__user_id__in=allowed) | Q(teammates__user_id__in=allowed)).distinct()
        hidden = dict(ShowcaseHide.objects.filter(makerspace=space, kind="project").values_list("project_id", "pk"))
        paginator = PageNumberPagination()
        paginator.page_size = directory.PAGE_SIZE
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response([
            {**row, "hidden": row["id"] in hidden, "hide_id": hidden.get(row["id"])}
            for row in project_page_payload(page, audience="member", viewer=request.user)])


class AdminHideListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[ADMIN_TAG], summary="Hide a member's skill or a project from this space's lists",
                   request=ShowcaseHideRequestSerializer,
                   responses={201: ShowcaseHideSerializer, 400: OpenApiResponse(ErrorSerializer), **ERRORS})
    @transaction.atomic
    def post(self, request, makerspace_id):
        space = _space(request, makerspace_id)
        data = ShowcaseHideRequestSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        lock_makerspaces((space.pk,), role="write")
        if values["kind"] == "skill":
            membership = get_object_or_404(_scoped_memberships(request, space), pk=values["membership_id"])
            key = directory.skill_key(values["skill_key"])
            profile = directory._shown_profile(membership)
            if profile is None or key not in {directory.skill_key(row["name"]) for row in directory._entries(profile)}:
                raise Http404
            row, _ = ShowcaseHide.objects.get_or_create(
                makerspace=space, kind="skill", membership=membership, skill_key=key,
                defaults={"reason": values.get("reason", ""), "hidden_by": request.user})
            audit.record(request.user, "showcase.skill_hidden", makerspace=space, target=membership.user,
                         meta={"membership_id": membership.pk})
        else:
            project = get_object_or_404(directory.gallery_queryset(space, include_hidden=True), pk=values["project_id"])
            allowed = unit_scope.allowed_user_ids(request.user, space.pk, MANAGE)
            if allowed is not None and not ({project.profile.user_id} | set(
                    project.teammates.values_list("user_id", flat=True))) & allowed:
                raise Http404
            row, _ = ShowcaseHide.objects.get_or_create(
                makerspace=space, kind="project", project_id=project.pk,
                defaults={"reason": values.get("reason", ""), "hidden_by": request.user})
            audit.record(request.user, "showcase.project_hidden", makerspace=space, target=project.profile.user,
                         meta={"project_id": project.pk})
        return Response(_hide(row), status=201)


def _hide(row):
    return {"id": row.pk, "kind": row.kind, "membership_id": row.membership_id, "skill_key": row.skill_key,
            "project_id": row.project_id, "reason": row.reason, "created_at": row.created_at}


class AdminHideDetailView(APIView):
    permission_classes = [IsActiveStaff]

    def _scoped_hide(self, request, makerspace_id, pk):
        space = _space(request, makerspace_id)
        row = get_object_or_404(ShowcaseHide.objects.select_related("membership__user"), pk=pk, makerspace=space)
        allowed = unit_scope.allowed_user_ids(request.user, space.pk, MANAGE)
        if allowed is not None and row.kind == "skill" and row.membership.user_id not in allowed:
            raise Http404
        if allowed is not None and row.kind == "project" and not AccountProject.objects.filter(
            Q(profile__user_id__in=allowed) | Q(teammates__user_id__in=allowed), pk=row.project_id,
        ).exists():
            raise Http404
        return space, row

    @extend_schema(tags=[ADMIN_TAG], summary="Read the reason for a current showcase hide in this space",
                   request=None, responses={200: ShowcaseHideSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        _, row = self._scoped_hide(request, makerspace_id, pk)
        return Response(ShowcaseHideSerializer(_hide(row)).data, headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=[ADMIN_TAG], summary="Show a hidden skill or project in this space again", request=None,
                   responses={204: None, **ERRORS})
    @transaction.atomic
    def delete(self, request, makerspace_id, pk):
        lock_makerspaces((_space(request, makerspace_id).pk,), role="write")
        space, row = self._scoped_hide(request, makerspace_id, pk)
        row.delete()
        action = "showcase.skill_restored" if row.kind == "skill" else "showcase.project_restored"
        audit.record(request.user, action, makerspace=space,
                     target=row.membership.user if row.membership_id else None,
                     meta={"membership_id": row.membership_id, "project_id": row.project_id})
        return Response(status=204)
