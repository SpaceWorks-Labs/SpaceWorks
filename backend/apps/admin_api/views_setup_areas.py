"""The setup wizard's areas: read what the space runs, and choose it with the installer's bundles."""
from django.core.exceptions import ValidationError
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_staff_limits import agreed, confirm_field, shown_field
from apps.admin_api.views_modules import _apply_module_change
from apps.makerspaces.module_install import ModuleInstallError
from apps.makerspaces.open_work import OpenWorkSerializer, open_work
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.setup_areas import AREAS
from apps.makerspaces.setup_areas_web import area_rows, save_areas
from apps.makerspaces.staff_limit_release import staff_limits_confirmed
from apps.makerspaces.switch_off_guards import require_switch_authority
from apps.openapi_errors import errors


class SetupAreaSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=list(AREAS))
    on = serializers.BooleanField()
    needs_administrator = serializers.BooleanField(help_text="A platform limit applies: only the platform administrator may switch it on.")


class SetupAreasSerializer(serializers.Serializer):
    areas = SetupAreaSerializer(many=True)
    open_work = OpenWorkSerializer(allow_null=True)


class SetupAreasChoiceSerializer(serializers.Serializer):
    areas = serializers.ListField(child=serializers.ChoiceField(choices=list(AREAS)), max_length=len(AREAS),
                                  help_text="Every area the space should run; an area left out is switched off and keeps its data.")
    shown = serializers.ListField(
        child=serializers.ChoiceField(choices=list(AREAS)), max_length=len(AREAS), required=False,
        help_text="The areas that were on in the list you chose from. When the space runs others by now, nothing is saved "
                  "(409 `stale_version`), so an area somebody just switched on is not switched off by an old list.")
    confirm_staff_limits = confirm_field()
    staff_limits_shown = shown_field()

    def validate_areas(self, value):
        return sorted(set(value))


class MakerspaceSetupAreasView(APIView):
    permission_classes = [IsActiveStaff]

    def _space(self, makerspace_id):
        return gate_local_action(self.request.user, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="id", pk=makerspace_id)

    @extend_schema(tags=["Makerspaces"], summary="List the setup areas and whether each is on",
                   request=None, responses={200: SetupAreasSerializer, **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        space = self._space(makerspace_id)
        response = Response({"areas": area_rows(request.user, space), "open_work": open_work(space.pk, request.user)})
        response["Cache-Control"] = "no-store"
        return response

    @extend_schema(tags=["Makerspaces"], summary="Choose the areas a space runs",
                   description="Switches the modules and features of each area on or off, with the installer's bundles. A new space "
                               "gets what the installer gives; choices made earlier are kept. Data is never deleted.",
                   request=SetupAreasChoiceSerializer, responses={200: SetupAreasSerializer, **errors(
                       400, 401, 403, 404, 409, e409="`stale_version`: the areas changed since `shown`. Open tag-outs, sessions or pauses, or a staff limit that needs confirmation.")})
    def post(self, request, makerspace_id):
        space = self._space(makerspace_id)
        require_switch_authority(request.user, space.pk)
        serializer = SetupAreasChoiceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data

        def change(space, areas, actor):
            with staff_limits_confirmed(agreed(values)):
                return save_areas(actor, space, areas, shown=values.get("shown"))
        still_open = open_work(space.pk, request.user)  # before the write: nothing may fail once the switch is saved
        try:
            space = _apply_module_change(change, space, values["areas"], request.user)
        except ModuleInstallError as exc:
            return Response({"detail": str(exc), "code": "module_install_refused"}, status=400)
        except ValidationError as exc:
            return Response({"detail": "; ".join(exc.messages), "code": "module_install_refused"}, status=400)
        return Response({"areas": area_rows(request.user, space), "open_work": still_open})
