"""Decision 223 (k): staff routes for minors and guardian consent (lane L3b).

`manage_members` records a minor, clears the record, and records a guardian's signature taken on paper or at
the desk; `manage_makerspace` publishes the guardian-consent text and edits the community policy. Every
route answers 404 while `membership.minors` is off (the policy route needs only `membership`), and every
write is audited by the service with ids, versions and field names only (never a birth date, a contact
detail or the consent text).
"""
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.reauthentication import require_recent_reauth
from apps.admin_api.guardian_terms_preview import (
    GuardianTermsPublishInputSerializer, GuardianTermsPublishPreviewSerializer, publish_preview,
)
from apps.admin_api.minor_guardian_accounts import MinorChangeView, with_guardian_accounts
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_member_memberships import _makerspace
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.core.ascii_int import ascii_int
from apps.makerspaces import community_policy, guardian_change, guardian_link, minors
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_user_queryset, require_space_wide
from apps.makerspaces.models import GuardianConsent, GuardianConsentTerms
from apps.makerspaces.person_by_email import person_by_email
from apps.makerspaces.serializers_community import (
    CommunityPolicySerializer, ConsentHistorySerializer, ConsentSerializer, DeskConsentInputSerializer, GuardianTermsSerializer,
    MinorProfileSerializer, MinorRecordInputSerializer, MinorVersionInputSerializer, minors_queryset, user_name,
)
from django.utils.translation import gettext

TAG = "Admin community"
MANAGE = rbac.Action.MANAGE_MAKERSPACE
MEMBERS = rbac.Action.MANAGE_MEMBERS


class _Pager(PageNumberPagination):
    page_size = 24


def _connected_to_space(users, space):
    """Audit M9: only people already tied to THIS space (a membership row or application, a guest pass,
    an event registration or a presence visit) can be looked up, so the route is not a platform-wide
    account oracle. Anything else answers the same 404 as a missing account."""
    from apps.events.models import EventRegistration
    from apps.makerspaces.guest_pass_invites import known_to_staff
    from apps.makerspaces.models import GuestPass, MakerspaceMembership
    from apps.presence.models import PresenceSession
    return users.filter(
        Q(pk__in=MakerspaceMembership.objects.filter(makerspace=space).values("user_id"))
        | Q(pk__in=known_to_staff(GuestPass.objects.filter(makerspace=space)).order_by().values("holder_id"))
        | Q(pk__in=EventRegistration.objects.filter(event__makerspace=space, member__isnull=False).values("member_id"))
        | Q(pk__in=PresenceSession.objects.filter(makerspace=space).values("account_id")))


def _person(actor, space, user_id=None, email=None):
    users = _connected_to_space(User.objects.filter(
        account_kind="member", is_active=True, retired_at__isnull=True, merged_into__isnull=True), space)
    users = narrow_user_queryset(users, actor, space.pk, "pk", MEMBERS)  # out of scope answers like no such account
    user = users.filter(pk=user_id).first() if user_id else person_by_email(users, email, field="user_email")
    if user is None:
        raise NotFound(gettext("No account matches that person."))
    return user


def _minors(actor, space):
    """The space's minor records inside the actor's unit scope (decision 2188)."""
    return narrow_user_queryset(minors_queryset(space), actor, space.pk, "user_id", MEMBERS)


def _profile(actor, space, profile_id):
    return get_object_or_404(_minors(actor, space), pk=profile_id)


class CommunityPolicyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Read the community policy",
                   description="Requires manage_makerspace and the membership module. Settings for minors, "
                               "volunteer credit and the join follow-up; a space that never saved it gets the "
                               "defaults. Each group only matters while its membership.* switch is on.",
                   responses={200: CommunityPolicySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = _makerspace(request.user, makerspace_id, MANAGE)
        require_module(space, "membership")
        return Response(CommunityPolicySerializer(community_policy.policy_for(space)).data)

    @extend_schema(tags=[TAG], summary="Change the community policy",
                   description="Partial update; changing a setting of a switched-off feature is refused with "
                               "`feature_disabled`. `volunteer_minutes_per_credit` is 0 (conversion off) or at "
                               "least 15; a smaller value is a 400 on that field. Audited with the changed "
                               "field names.",
                   request=CommunityPolicySerializer(partial=True), responses={200: CommunityPolicySerializer, **ERRORS})
    def patch(self, request, makerspace_id):
        space = _makerspace(request.user, makerspace_id, MANAGE)
        require_module(space, "membership")
        require_space_wide(request.user, space.pk, MANAGE)
        data = CommunityPolicySerializer(community_policy.policy_for(space), data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(CommunityPolicySerializer(
            community_policy.update_policy(request.user, space, dict(data.validated_data))).data)


class MinorProfileListView(MinorChangeView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "minor_person_lookup"
    pagination_class = _Pager

    @extend_schema(tags=[TAG], summary="List the minors recorded in a space",
                   description="Requires manage_members and membership.minors. Shows an age or an 'under age' "
                               "declaration, never the birth date.",
                   parameters=[OpenApiParameter("id", int, description="Only this record (the link of a notice).")],
                   responses={200: MinorProfileSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "minors")
        rows, wanted = _minors(request.user, space), request.query_params.get("id")
        if wanted:
            rows = rows.filter(pk=ascii_int(wanted) or 0)
        pager = _Pager()
        page = pager.paginate_queryset(rows, request)
        return pager.get_paginated_response(with_guardian_accounts(request.user, space, page))

    @extend_schema(tags=[TAG], summary="Record a person as a minor",
                   description="By account id or e-mail, with a birth date or an 'under age' declaration and "
                               "the guardian (an account, or name and contact). Without `record_version` it only creates: 409 "
                               "`minor_already_recorded` with the `current` record when the person has one, cleared or not. With it "
                               "the record is changed: a field left out keeps its value, and a blank guardian field never removes "
                               "the guardian or ends a consent. A changed name, e-mail or phone needs the answer "
                               "`guardian_change`: `correction` keeps the consents, `another_person` or no answer ends them. "
                               "A new e-mail over a connected account needs `guardian_change` (400 otherwise). "
                               "`remove_guardian` alone takes the guardian off and ends the consents. A guardian known "
                               "only by e-mail is sent a single-use link to sign online when the address is new or changed. "
                               "An older `record_version` is refused with 409 `stale_minor_version` and the `current` record. "
                               "Audited as "
                               "membership.minor_recorded or membership.minor_guardian_removed.",
                   request=MinorRecordInputSerializer, responses={201: MinorProfileSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "minors")
        data = MinorRecordInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        user = _person(request.user, space, values.pop("user_id", None), values.pop("user_email", None))
        version = values.pop("record_version", None)
        current = minors.profile_for(space, user)
        removing = values.pop("remove_guardian", False)
        if current is not None:  # before the lookups below, which would hide it behind a 404; again under the lock
            guardian_change.require_current(current, version, only_new=not version and not removing)
        if removing:
            removed = minors.remove_guardian(request.user, space, user, version)
            return Response(*with_guardian_accounts(request.user, space, [removed]), status=status.HTTP_201_CREATED)
        guardian_id = values.pop("guardian_user_id", None)
        # Keeping the guardian on record is not a lookup: they may have left the space since (screens-07 r2 F2).
        kept = bool(guardian_id and current and current.guardian_user_id == guardian_id)
        guardian = current.guardian_user if kept else _person(request.user, space, guardian_id) if guardian_id else None
        profile = minors.record_minor(request.user, space, user, guardian_user=guardian, record_version=version,
                                      only_new=not version, **values)
        payload, = with_guardian_accounts(request.user, space, [profile])
        if profile.guardian_link_due is not None:
            payload["guardian_link_sent"] = profile.guardian_link_due and guardian_link.send_link(profile)
        return Response(payload, status=status.HTTP_201_CREATED)


class MinorClearView(MinorChangeView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Stop treating a person as a minor",
                   description="Came of age or recorded by mistake. Consents stay as history. An older `record_version` is "
                               "refused with 409 `stale_minor_version` and the `current` record. Audited.",
                   request=MinorVersionInputSerializer, responses={200: MinorProfileSerializer, **ERRORS})
    def post(self, request, makerspace_id, profile_id):
        space = staff_space(request.user, makerspace_id, "minors")
        data = MinorVersionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = minors.clear_minor(request.user, _profile(request.user, space, profile_id), data.validated_data.get("record_version"))
        return Response(*with_guardian_accounts(request.user, space, [row]))


class MinorGuardianLinkView(MinorChangeView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "minor_person_lookup"

    @extend_schema(tags=[TAG], summary="Ask the guardian to sign again",
                   description="Mails a guardian recorded by e-mail a new link; a connected account gets a notice instead, at most one per two "
                               "minutes (429 `guardian_asked_recently`), and `guardian_asked` says so. Only without a current consent (409 "
                               "`guardian_link_not_needed` otherwise). Every earlier link ends. At most five mails a day per "
                               "record and address, the one after a save included (429 `guardian_link_limit`); never to an "
                               "address whose owner said they are not the guardian (409 `guardian_link_refused`). `guardian_link_sent` says whether the mail went out. "
                               "An older `record_version` is refused with 409 `stale_minor_version` and the `current` record. "
                               "Audited as membership.minor_guardian_link_resent or membership.minor_guardian_asked_again.",
                   request=MinorVersionInputSerializer, responses={200: MinorProfileSerializer, **ERRORS})
    def post(self, request, makerspace_id, profile_id):
        space = staff_space(request.user, makerspace_id, "minors")
        data = MinorVersionInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        profile, sent = guardian_link.resend(request.user, space, _profile(request.user, space, profile_id).pk,
                                             data.validated_data.get("record_version"))
        payload, = with_guardian_accounts(request.user, space, [profile])
        return Response({**payload, "guardian_asked" if profile.guardian_user_id else "guardian_link_sent": sent})


def _consent_row(consent, now):
    return {"id": consent.pk, "terms_version": consent.terms_version, "method": consent.method,
            "signed_at": consent.signed_at, "valid_until": consent.valid_until, "revoked_at": consent.revoked_at,
            "signer": consent.signed_name or (user_name(consent.guardian_user) if consent.guardian_user_id else ""),
            "recorded_by_name": user_name(consent.recorded_by) if consent.recorded_by_id else "",
            "revoked_by_name": user_name(consent.revoked_by) if consent.revoked_by_id else "",
            "is_live": consent.revoked_at is None and consent.valid_until > now}


class MinorConsentRecordView(MinorChangeView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List every guardian consent of a minor",
                   description="Requires manage_members and membership.minors. Newest first, including expired "
                               "and revoked consents, so staff can revoke an OLDER consent that is still live "
                               "(each is revoked through the consent revoke route). Read-only; nothing is audited.",
                   responses={200: ConsentHistorySerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id, profile_id):
        space = staff_space(request.user, makerspace_id, "minors")
        profile = _profile(request.user, space, profile_id)
        now = timezone.now()
        rows = profile.consents.select_related("guardian_user", "recorded_by", "revoked_by")
        return Response([_consent_row(row, now) for row in rows])

    @extend_schema(tags=[TAG], summary="Record a guardian's signature taken at the desk",
                   description="Paper or in person, on the CURRENT consent text. 409 `guardian_terms_missing` "
                               "when no text is published; `guardian_terms_changed` when `terms_version` is not the current one; operation_id_reused when an operation ID is replayed with "
                               "different consent details, actor or terms. "
                               "An older `record_version` is refused with 409 `stale_minor_version` and the `current` record. Valid for consent_valid_days. Audited.",
                   request=DeskConsentInputSerializer, responses={201: ConsentSerializer, **ERRORS})
    def post(self, request, makerspace_id, profile_id):
        space = staff_space(request.user, makerspace_id, "minors")
        data = DeskConsentInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        consent = minors.sign_consent(
            request.user, _profile(request.user, space, profile_id), values["signed_name"], accepted=values["accepted"],
            method=GuardianConsent.Method.STAFF_RECORDED, operation_id=values.get("operation_id") or None,
            record_version=values.get("record_version"), terms_version=values.get("terms_version"))
        return Response(ConsentSerializer(consent).data, status=status.HTTP_201_CREATED)


class GuardianConsentRevokeView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Revoke a guardian consent",
                   description="The minor is refused again until a new consent is signed. Audited.",
                   request=None, responses={200: ConsentSerializer, **ERRORS})
    def post(self, request, makerspace_id, consent_id):
        space = staff_space(request.user, makerspace_id, "minors")
        row = get_object_or_404(GuardianConsent.objects.select_related("makerspace"), pk=consent_id, makerspace=space,
                                profile__in=_minors(request.user, space))
        return Response(ConsentSerializer(minors.revoke_consent(request.user, row)).data)


class GuardianTermsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List the guardian-consent texts",
                   description="Every published version, newest first; one is active. Requires manage_members "
                               "and membership.minors.",
                   responses={200: GuardianTermsSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "minors")
        return Response(GuardianTermsSerializer(GuardianConsentTerms.objects.filter(makerspace=space), many=True).data)

    @extend_schema(tags=[TAG], summary="Publish new guardian-consent text",
                   description="Requires manage_makerspace and a recent re-authentication (403 "
                               "`recent_reauth_required`, decisions 2058/2093). The previous version is kept and "
                               "superseded; guardians are asked to sign again, like a new waiver. Audited. With "
                               "`dry_run: true` nothing is written or audited: the 200 answer counts the live "
                               "consents that would lapse and the guardian accounts that would be e-mailed.",
                   request=GuardianTermsPublishInputSerializer,
                   responses={201: GuardianTermsSerializer, 200: GuardianTermsPublishPreviewSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "minors", MANAGE)
        require_space_wide(request.user, space.pk, MANAGE)
        data = GuardianTermsPublishInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        # After the space check (a foreign or switched-off space stays a plain 404) and the field check.
        require_recent_reauth(request)
        if data.validated_data["dry_run"]:
            return Response(GuardianTermsPublishPreviewSerializer(
                publish_preview(space, version=data.validated_data["version"])).data)
        terms = minors.publish_terms(request.user, space, data.validated_data["body"],
                                     data.validated_data["version"])
        return Response(GuardianTermsSerializer(terms).data, status=status.HTTP_201_CREATED)
