from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.admin_api.machine_access import resolve_machine
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_machine_candidates import OperatorCandidateSerializer
from apps.machines import access
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset


class MachineOperatorCandidatesView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin machines'],
        summary='List active members eligible for machine operator assignment',
        request=None,
        responses={
            200: OperatorCandidateSerializer(many=True),
            403: OpenApiResponse(description='Operator delegation is not permitted.'),
            404: OpenApiResponse(description='Machine not found.'),
        },
    )
    def get(self, request, pk, *args, **kwargs):
        machine = resolve_machine(request.user, pk)
        if not access.can_delegate_operators(request.user, machine):
            raise PermissionDenied()
        require_module(machine.makerspace_id, 'machines')
        people = access.operator_holders(machine.makerspace_id).filter(person_q()).order_by('username', 'pk')
        people = narrow_user_queryset(people, request.user, machine.makerspace_id, 'pk', 'manage_machines')  # decision 963
        return Response(OperatorCandidateSerializer(people, many=True).data)
