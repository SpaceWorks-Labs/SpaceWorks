"""D09 EXEC shard 01 (decisions 944/954): mounts that lanes A and C could not declare before the executor extensions.

Each declaration opts into exactly the extension its blocker needed (graph_bound, serializer_ctor, custom_save,
lifecycle, repeat_noop, missing, json_rendered, address_body); the claims are re-derived from live source by
generated_service_census_D09 and proven from execution by generated_service_http_census_D09. MOUNTS lists this
shard's keys so test_service_exec_mounts_census_D09 can prove them without other lanes' declarations in the way.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.generated_service_effects_census_D09 import EFFECTS, Effect, register
from tests.census.generated_service_setup_census_D09 import active_waiver, enable_features

_BEFORE = set(EFFECTS)
DENY = {"browser": (404, "not_found"), "native": (403, "permission_denied")}
SPACE = {"makerspace": "space"}


def _person(tag):
    from apps.accounts.models import User

    suffix = uuid4().hex[:10]
    return User.objects.create_user(username=f"d09x-{tag}-{suffix}", email=f"d09x-{tag}-{suffix}@example.test", password="password")


def _space(world, foreign):
    return world.other_space if foreign else world.space


# --- guardian terms / consents / minors (membership.minors) -----------------------------------------------------------
def minors_on(world):
    enable_features(world, "membership.minors")
    return {}


def _profile(space):
    from apps.makerspaces.models import MinorProfile

    return MinorProfile.objects.create(makerspace=space, user=_person("minor"), declared_under_age=True)


def _terms(space):
    from apps.makerspaces.models import GuardianConsentTerms

    return GuardianConsentTerms.objects.filter(makerspace=space, is_active=True).first() or GuardianConsentTerms.objects.create(
        makerspace=space, body="Census guardian terms", version="census-terms-1", is_active=True)


def profile_with_terms(world):
    enable_features(world, "membership.minors")
    _terms(world.space)
    return {"profile_id": _profile(world.space).pk}


def profile_foreign(world):
    _terms(world.other_space)
    return {"profile_id": _profile(world.other_space).pk}


def profile_plain(world):
    enable_features(world, "membership.minors")
    return {"profile_id": _profile(world.space).pk}


def profile_plain_foreign(world):
    return {"profile_id": _profile(world.other_space).pk}


TERMS, CONSENT, MINOR = "makerspaces.GuardianConsentTerms", "makerspaces.GuardianConsent", "makerspaces.MinorProfile"

register("apps.admin_api.views_community_minors.GuardianTermsView", "POST", Effect(
    audit=("membership.guardian_terms_published",), tables=(TERMS,),
    rows={TERMS: {"body": "body", "version": "version"}}, scope={TERMS: SPACE},
    values={"body": "Census guardian terms two", "version": "census-terms-2"}, status=201,
    sources=("apps.makerspaces.minors.publish_terms",),
    actions=("manage_makerspace",), gates=("membership", "membership.minors"), setup=minors_on, graph_bound=640, outsider=DENY,
))

register("apps.admin_api.views_community_minors.MinorConsentRecordView", "POST", Effect(
    graph_bound=384,
    audit=("membership.guardian_consent_signed",), tables=(CONSENT,), rows={CONSENT: {"signed_name": "signed_name"}},
    scope={CONSENT: SPACE}, after={CONSENT: {"method": "staff_recorded", "recorded_by": "set"}},
    values={"signed_name": "Census guardian", "accepted": True}, status=201,
    sources=("apps.makerspaces.minors.sign_consent",),
    actions=("manage_members",), gates=("membership", "membership.minors"), setup=profile_with_terms,
    custom_save=(CONSENT,), repeat_noop=True, object_keys=("profile_id",), address_body=True, foreign=profile_foreign, outsider=DENY,
))

register("apps.admin_api.views_community_minors.MinorClearView", "POST", Effect(
    graph_bound=384,
    audit=("membership.minor_cleared",), tables=(MINOR,), rows={MINOR: {}}, scope={MINOR: SPACE},
    after={MINOR: {"cleared_at": "set"}}, sources=("apps.makerspaces.minors.clear_minor",),
    actions=("manage_members",), gates=("membership", "membership.minors"), json_rendered=True,
    repeat_noop=True, address_body=True,
    object_keys=("profile_id",), foreign=profile_plain_foreign, setup=profile_plain, outsider=DENY,
))


# --- guest passes / day-pass products (membership.guest_passes, membership.day_passes) ---------------------------------
def _guest_pass(space):
    from django.utils import timezone

    from apps.makerspaces.models import GuestPass

    now = timezone.now()
    return GuestPass.objects.create(
        makerspace=space, holder=_person("holder"), kind="day", status="issued", valid_from=now,
        valid_until=now + timedelta(hours=8), pass_date=now.date(), entitlements={"presence": True})


def pass_ready(world):
    enable_features(world, "membership.guest_passes")
    active_waiver(world)
    return {"pass_id": _guest_pass(world.space).pk}


def pass_foreign(world):
    return {"pass_id": _guest_pass(world.other_space).pk}


PASS, PRODUCT = "makerspaces.GuestPass", "makerspaces.DayPassProduct"

register("apps.admin_api.views_guest_passes.GuestPassRevokeView", "POST", Effect(
    audit=("membership.guest_pass_revoked",), tables=(PASS,), rows={PASS: {"revoked_reason": "reason"}}, scope={PASS: SPACE},
    after={PASS: {"status": "revoked", "revoked_at": "set", "revoked_by": "set"}}, values={"reason": "Census revoke"},
    sources=("apps.makerspaces.guest_pass_lifecycle.revoke_pass",),
    actions=("manage_members",), gates=("membership", "membership.guest_passes"), setup=pass_ready, graph_bound=640,
    object_keys=("pass_id",), address_body=True, foreign=pass_foreign, outsider=DENY,
))


def day_passes_on(world):
    enable_features(world, "membership.day_passes")
    return {}


def _product(space):
    from apps.makerspaces.models import DayPassProduct

    return DayPassProduct.objects.create(makerspace=space, name="Census day pass", amount=0, entitlements={})


def product_ready(world):
    enable_features(world, "membership.day_passes")
    return {"product_id": _product(world.space).pk}


def product_foreign(world):
    return {"product_id": _product(world.other_space).pk}


register("apps.admin_api.views_guest_pass_settings.DayPassProductListView", "POST", Effect(
    audit=("membership.day_pass_product_saved",), tables=(PRODUCT,), rows={PRODUCT: {"name": "name"}}, scope={PRODUCT: SPACE},
    values={"name": "Census created pass", "amount": 0}, status=201,
    sources=("apps.makerspaces.guest_pass_day.save_product",),
    actions=("manage_makerspace",), gates=("membership", "membership.day_passes"), setup=day_passes_on,
    serializer_ctor=True, outsider=DENY,
))

register("apps.admin_api.views_guest_pass_settings.DayPassProductDetailView", "PATCH", Effect(
    audit=("membership.day_pass_product_saved",), tables=(PRODUCT,), rows={PRODUCT: {"name": "name"}}, scope={PRODUCT: SPACE},
    values={"name": "Census renamed pass", "amount": 0}, sources=("apps.makerspaces.guest_pass_day.save_product",),
    actions=("manage_makerspace",), gates=("membership", "membership.day_passes"), setup=product_ready,
    serializer_ctor=True, object_keys=("product_id",), address_body=True, foreign=product_foreign, outsider=DENY,
))


# --- volunteer hours and credits (membership.volunteer_credit) --------------------------------------------------------
ENTRY, CREDIT = "makerspaces.VolunteerHourEntry", "makerspaces.VolunteerCredit"


def _entry(space, member):
    from datetime import date

    from apps.makerspaces.models import VolunteerHourEntry

    return VolunteerHourEntry.objects.create(makerspace=space, member=member, minutes=30, worked_on=date.today(), status="pending")


def entry_ready(world):
    enable_features(world, "membership.volunteer_credit")
    return {"entry_id": _entry(world.space, world.member).pk}


def entry_foreign(world):
    return {"entry_id": _entry(world.other_space, world.outsider).pk}


def _credit(space, member, creator):
    from apps.makerspaces.models import VolunteerCredit

    return VolunteerCredit.objects.create(makerspace=space, member=member, minutes_converted=60, kind="discount", amount=5,
                                          currency="usd", created_by=creator)


def credit_ready(world):
    enable_features(world, "membership.volunteer_credit")
    return {"credit_id": _credit(world.space, world.member, world.staff).pk}


def credit_foreign(world):
    return {"credit_id": _credit(world.other_space, world.outsider, world.outsider).pk}


register("apps.admin_api.views_community_volunteer.VolunteerHoursDecideView", "POST", Effect(
    graph_bound=640,
    audit=("membership.volunteer_hours_decided",), tables=(ENTRY,), rows={ENTRY: {"review_note": "note"}}, scope={ENTRY: SPACE},
    after={ENTRY: {"status": "rejected", "reviewed_by": "set", "reviewed_at": "set"}},
    values={"approve": False, "note": "Census note"},
    sources=("apps.makerspaces.volunteer_hours.review_entry", "apps.makerspaces.volunteer_credit.convert_available_minutes"),
    actions=("manage_members",), gates=("membership", "membership.volunteer_credit"), setup=entry_ready,
    lifecycle=(CREDIT,), object_keys=("entry_id",), address_body=True, foreign=entry_foreign, outsider=DENY,
))

register("apps.admin_api.views_community_volunteer.VolunteerCreditVoidView", "POST", Effect(
    graph_bound=384,
    audit=("membership.volunteer_credit_voided",), tables=(CREDIT,), rows={CREDIT: {"void_reason": "reason"}}, scope={CREDIT: SPACE},
    after={CREDIT: {"status": "void"}}, values={"reason": "Census void"},
    sources=("apps.makerspaces.volunteer_credit.void_credit",),
    actions=("manage_members",), gates=("membership", "membership.volunteer_credit"), setup=credit_ready,
    repeat_noop=True, object_keys=("credit_id",), address_body=True, foreign=credit_foreign, outsider=DENY,
))


# --- invitation requests (membership) --------------------------------------------------------------------------------
def _invitation(space):
    from apps.makerspaces.models import InvitationRequest

    return InvitationRequest.objects.create(makerspace=space, name="Census asker", email=f"ask-{uuid4().hex[:8]}@example.test")


def invitation_ready(world):
    return {"pk": _invitation(world.space).pk}


def invitation_foreign(world):
    return {"pk": _invitation(world.other_space).pk}


register("apps.admin_api.views_invitation_requests.InvitationRequestDeclineView", "POST", Effect(
    graph_bound=384,
    audit=("invitation_request.declined",), tables=("makerspaces.InvitationRequest",), rows={"makerspaces.InvitationRequest": {}},
    scope={"makerspaces.InvitationRequest": SPACE},
    after={"makerspaces.InvitationRequest": {"status": "declined", "handled_by": "set", "handled_at": "set"}},
    sources=("apps.makerspaces.invitation_request_services.decline_request",),
    actions=("manage_members",), gates=("membership",), bodyless=True, setup=invitation_ready,
    object_keys=("pk",), foreign=invitation_foreign, outsider=DENY, missing=DENY, foreign_refusal=DENY,
))


# MeView PATCH is NOT declared: PreferredLocaleUpdateSerializer has a custom root decoder whose HTTP grammar the corpus
# builder (not the service executor) refuses; that is a construction/read-projection gap, outside this executor.

MOUNTS = tuple(sorted(set(EFFECTS) - _BEFORE))
