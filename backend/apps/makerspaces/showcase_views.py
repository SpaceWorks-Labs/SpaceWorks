"""Member project API: the caller's own projects, teammates and images (decisions 978-982).

Mounted under `/api/v1/member/projects/...`. The owner is always `request.user`; no route takes a profile or
owner id. A project is reachable only by its owner or a teammate (404 for everyone else). Responses are the
`owner` audience of the shared payload, so a teammate sees and edits exactly what the owner does.
"""

from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.accounts.models import User
from apps.hardware_requests.exceptions import ErrorSerializer

from . import showcase_images, showcase_project_write as write
from .account_profile import account_profile_for
from .account_profile_views import ERRORS, AccountOwnerView
from .models_account_profile import AccountProject
from .showcase_projects import project_page_payload, project_payload, visible_projects
from .showcase_serializers import (
    ShowcaseImageAttachSerializer, PersonSearchSerializer, ShowcaseProjectWriteSerializer, ShowcaseProjectPageSerializer,
    ShowcaseProjectSerializer, TeammateAddSerializer,
)

TAG = "Member projects"
PROJECT_ERRORS = {**ERRORS, 400: OpenApiResponse(ErrorSerializer, description="Invalid request.")}


def _one(request, project_id):
    project = AccountProject.objects.select_related("profile__user").prefetch_related(
        "gallery", "teammates__user").get(pk=project_id)
    return Response(ShowcaseProjectSerializer(project_payload(project, audience="owner", viewer=request.user)).data)


class MyProjectsView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="List my projects, including ones I was added to and drafts",
                   request=None, responses={200: ShowcaseProjectPageSerializer, **ERRORS})
    def get(self, request):
        from rest_framework.pagination import PageNumberPagination

        user = self.actor(request)
        profile = account_profile_for(user)
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(visible_projects(profile, owner=True).order_by("-updated_at", "-pk"),
                                           request, view=self)
        return paginator.get_paginated_response(ShowcaseProjectSerializer(
            project_page_payload(page, audience="owner", viewer=user), many=True).data)

    @extend_schema(tags=[TAG], summary="Create a project (a draft unless public_visible is true)",
                   request=ShowcaseProjectWriteSerializer, responses={201: ShowcaseProjectSerializer, **PROJECT_ERRORS})
    def post(self, request):
        user = self.actor(request)
        data = ShowcaseProjectWriteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        project = write.create_project(user, data.validated_data)
        response = _one(request, project.pk)
        response.status_code = 201
        return response


class MyProjectDetailView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Read one of my projects", request=None,
                   responses={200: ShowcaseProjectSerializer, **ERRORS})
    def get(self, request, pk):
        user = self.actor(request)
        write.editable_project(user, pk)
        return _one(request, pk)

    @extend_schema(tags=[TAG], summary="Edit a project (owner or teammate)", request=ShowcaseProjectWriteSerializer,
                   responses={200: ShowcaseProjectSerializer, **PROJECT_ERRORS})
    def patch(self, request, pk):
        user = self.actor(request)
        write.editable_project(user, pk)
        data = ShowcaseProjectWriteSerializer(AccountProject.objects.get(pk=pk), data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        write.update_project(user, pk, data.validated_data)
        return _one(request, pk)

    @extend_schema(tags=[TAG], summary="Delete a project (owner only)", request=None,
                   responses={204: None, **ERRORS})
    def delete(self, request, pk):
        write.delete_project(self.actor(request), pk)
        return Response(status=204)


class ProjectTeammatesView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Add an adult teammate or invite a minor (project owner only)",
                   request=TeammateAddSerializer, responses={200: ShowcaseProjectSerializer, **PROJECT_ERRORS})
    def post(self, request, pk):
        user = self.actor(request)
        data = TeammateAddSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        write.add_teammate(user, pk, data.validated_data)
        return _one(request, pk)


class ProjectTeammateDetailView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Remove a teammate (owner), or leave the project (yourself)",
                   request=None, responses={200: ShowcaseProjectSerializer, 204: None, **ERRORS})
    def delete(self, request, pk, user_id):
        user = self.actor(request)
        write.remove_teammate(user, pk, user_id)
        if user_id == user.pk:
            return Response(status=204)  # a teammate who left can no longer read the project
        return _one(request, pk)


class TeammateSearchView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Find people in my spaces to add as teammates",
                   parameters=[OpenApiParameter("q", str, description="Name or handle; at least 2 characters.")],
                   request=None, responses={200: PersonSearchSerializer, **ERRORS})
    def get(self, request):
        from .account_profile_minors import active_space_ids
        from .account_profile_read import account_is_listable
        from .showcase_projects import _person

        user = self.actor(request)
        query = (request.query_params.get("q") or "").strip()[:60]
        if len(query) < 2:
            return Response(PersonSearchSerializer({"results": []}).data)
        # Never username or email: a login name can be an address, and matching on it would be an oracle.
        people = User.objects.filter(
            Q(display_name__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query)
            | Q(public_handle__handle__icontains=query),
            makerspace_memberships__makerspace_id__in=active_space_ids(user), makerspace_memberships__status="active", is_active=True,
        ).exclude(pk=user.pk).distinct().select_related("account_profile").order_by("pk")[:60]
        results = []
        for person in people:
            row = _person(person, audience="owner") if account_is_listable(person) else None
            if row is not None:
                results.append(row)
            if len(results) == 20:
                break
        return Response(PersonSearchSerializer({"results": results}).data)


class ProjectBannerView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Attach an uploaded image as the project banner",
                   request=ShowcaseImageAttachSerializer,
                   responses={200: ShowcaseProjectSerializer, 503: OpenApiResponse(ErrorSerializer), **PROJECT_ERRORS})
    def put(self, request, pk):
        user = self.actor(request)
        write.editable_project(user, pk)
        data = ShowcaseImageAttachSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            showcase_images.vet_key(user, data.validated_data["object_key"])
        except showcase_images.ImageStorageUnavailable:
            return _unavailable()
        showcase_images.set_banner(user, pk, data.validated_data["object_key"])
        return _one(request, pk)

    @extend_schema(tags=[TAG], summary="Remove the project banner", request=None,
                   responses={200: ShowcaseProjectSerializer, **ERRORS})
    def delete(self, request, pk):
        user = self.actor(request)
        showcase_images.set_banner(user, pk, "")
        return _one(request, pk)


class ProjectGalleryImagesView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Add an uploaded image to the project gallery",
                   request=ShowcaseImageAttachSerializer,
                   responses={201: ShowcaseProjectSerializer, 503: OpenApiResponse(ErrorSerializer), **PROJECT_ERRORS})
    def post(self, request, pk):
        user = self.actor(request)
        write.editable_project(user, pk)
        data = ShowcaseImageAttachSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            showcase_images.vet_key(user, data.validated_data["object_key"])
        except showcase_images.ImageStorageUnavailable:
            return _unavailable()
        showcase_images.add_gallery_image(user, pk, data.validated_data["object_key"],
                                          data.validated_data.get("caption", ""))
        response = _one(request, pk)
        response.status_code = 201
        return response


class ProjectGalleryImageDetailView(AccountOwnerView):
    @extend_schema(tags=[TAG], summary="Remove a gallery image", request=None,
                   responses={200: ShowcaseProjectSerializer, **ERRORS})
    def delete(self, request, pk, image_id):
        user = self.actor(request)
        showcase_images.remove_gallery_image(user, pk, image_id)
        return _one(request, pk)


def _unavailable():
    from apps.evidence.responses import storage_unavailable_response

    return storage_unavailable_response()
