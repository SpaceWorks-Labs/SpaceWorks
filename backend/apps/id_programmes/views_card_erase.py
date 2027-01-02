from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.pii_presentation import require_pii_access
from apps.openapi_errors import errors

from .access import MANAGE, card_for
from .card_erase import erase_unlinked
from .serializers import IdProgrammeCardSerializer
from .views_cards import TAGS


class ProgrammeCardEraseView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Erase the person from a card that has no account", request=None,
                   description="Needs programme management and an open personal-data window. Removes name, "
                               "email, answers, photo and files, and revokes the card. A card linked to an "
                               "account answers 409 `linked_account`. Cannot be undone.",
                   responses={200: IdProgrammeCardSerializer, **errors(401, 403, 404, 409)})
    def post(self, request, pk):
        card = card_for(request.user, pk, MANAGE)
        require_pii_access(request.user, card.makerspace_id)
        card = erase_unlinked(request.user, card)
        return Response(IdProgrammeCardSerializer(card, context={"request": request}).data)
