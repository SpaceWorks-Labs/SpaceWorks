"""A Space Manager edits their own space's chat message templates (#190 follow-up).

The same editor, validation and audit rows (``chat_template.saved`` / ``.deleted``) as the
superadmin path in ``views_platform_chat_templates``, which stays as it is. Authority is
``MANAGE_MAKERSPACE`` in this space, resolved through rbac -- the action the chat rooms
themselves (``admin-notification-destinations``) already need, since a template decides
what those rooms are told. No new role or action. The superadmin reaches it too, through
the console surface rule, like every other space setting.
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework.permissions import SAFE_METHODS

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.servability import servable_queryset
from apps.openapi_errors import errors

from .views_platform_chat_templates import (
    ChatTemplateDetailBase,
    ChatTemplateListBase,
    ChatTemplatePageSerializer,
    ChatTemplateSerializer,
)

TAGS = ["Makerspaces"]


class _SpaceScoped:
    def _space(self, request, makerspace_id):
        require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace_id)
        if request.method not in SAFE_METHODS:  # these texts go to every unit (decision 2252)
            require_space_wide(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        return get_object_or_404(servable_queryset(), pk=makerspace_id)


@extend_schema_view(
    get=extend_schema(operation_id="api_v1_admin_makerspace_chat_templates_list",
                      tags=TAGS, summary="List this space's chat message templates",
                      responses={200: ChatTemplatePageSerializer, **errors(401, 403, 404)}),
    post=extend_schema(tags=TAGS, summary="Add a chat message template for one event in this space",
                       request=ChatTemplateSerializer, responses={201: ChatTemplateSerializer, **errors(400, 401, 403, 404, 423)}),
)
class SpaceChatTemplateListCreateView(_SpaceScoped, ChatTemplateListBase):
    permission_classes = [IsActiveStaff]


@extend_schema_view(
    patch=extend_schema(tags=TAGS, summary="Change one of this space's chat message templates", request=ChatTemplateSerializer,
                        responses={200: ChatTemplateSerializer, **errors(400, 401, 403, 404, 423)}),
    delete=extend_schema(tags=TAGS, summary="Remove a chat template (the event goes back to the built-in text)",
                         request=None, responses={204: None, **errors(401, 403, 404, 423)}),
)
class SpaceChatTemplateDetailView(_SpaceScoped, ChatTemplateDetailBase):
    permission_classes = [IsActiveStaff]
