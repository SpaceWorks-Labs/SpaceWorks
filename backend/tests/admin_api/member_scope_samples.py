"""Small staff views, one per way a member-naming handler once slipped past `member_scope_walk` (B15-r2 F7)."""
from rest_framework import generics, serializers
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.makerspaces.member_unit_scope import narrow_user_queryset


class _Creates:
    def post(self, request):
        return Response({"payer": self.who(request)})


class _Helps:
    def who(self, request):
        return request.data["member_id"]


class InheritedHandler(_Creates, _Helps, APIView):
    def get(self, request):
        return Response({})


class PersonSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()


class HookBesideOwnHandler(generics.ListAPIView):
    serializer_class = PersonSerializer

    def post(self, request):
        return Response({})


class OtherWords(APIView):
    def post(self, request):
        return Response({"attendee": request.data["to_email"]})


@api_view(["GET"])
def function_view(request):
    return Response({"member_id": 1})


class Narrowed(APIView):
    def get(self, request):
        rows = narrow_user_queryset(None, request.user, 1, "member_id")
        return Response({"member_id": rows})
