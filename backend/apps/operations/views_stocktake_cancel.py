"""Stocktake cancel and count-line removal (persona-fx-lending F11)."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.operations.serializers import EmptySerializer, StocktakeSerializer
from apps.operations.services_stocktake_cancel import cancel_stocktake, remove_stocktake_line
from apps.operations.views_stocktake import STOCKTAKE_ERROR_RESPONSES, _stocktake_for_action


class StocktakeCancelView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = EmptySerializer

    @extend_schema(tags=["Stocktake"], summary="Cancel a stocktake that has not been applied",
                   description="Changes no stock. Allowed for the person who started it or a manage_makerspace approver.",
                   request=None, responses={200: StocktakeSerializer, **STOCKTAKE_ERROR_RESPONSES})
    def post(self, request, pk, *args, **kwargs):
        stocktake = _stocktake_for_action(request.user, pk, rbac.Action.EDIT_INVENTORY)
        return Response(StocktakeSerializer(cancel_stocktake(request.user, stocktake), context={"request": request}).data)


class StocktakeLineDeleteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Stocktake"], summary="Remove a count line before the stocktake is completed",
                   request=None, responses={204: None, **STOCKTAKE_ERROR_RESPONSES})
    def delete(self, request, pk, line_id, *args, **kwargs):
        stocktake = _stocktake_for_action(request.user, pk, rbac.Action.EDIT_INVENTORY)
        remove_stocktake_line(request.user, stocktake, line_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
