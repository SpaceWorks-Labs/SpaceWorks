"""Membership-module purge collectors (profiles, projects, requests, member ID cards).

Split out of `module_purge_collectors` to keep that barrel under the file-size ceiling; the
same two rules apply (only what the module owns; model imports stay function-local).
"""
from apps.makerspaces.module_purge_collectors_single_model import _counts, _delete


def membership_public_image_keys(makerspace):
    """Avatars and project images, collected BEFORE the rows that name them go.

    Without this the objects outlive every row that could name them: nothing else in the
    system knows a `member/<id>/...` key exists once the profile is deleted, so they
    would sit in the bucket forever and keep counting against the space's storage.
    """
    from apps.makerspaces.models import MemberProfile, MemberProject

    keys = list(
        MemberProfile.objects.filter(membership__makerspace=makerspace).values_list(
            "avatar_key", flat=True
        )
    )
    keys += list(
        MemberProject.objects.filter(
            profile__membership__makerspace=makerspace
        ).values_list("image_key", flat=True)
    )
    from apps.makerspaces.account_profile_purge import without_account_held

    return without_account_held(list(dict.fromkeys(keys)))


def membership_private_keys(makerspace, add):
    """Card photos: private objects deleted with the module (bytes are faces)."""
    from apps.makerspaces.models import MemberCard

    for key in MemberCard.objects.filter(makerspace=makerspace).values_list("photo_object_key", flat=True):
        if key:
            add(key)
            add(f"staging/{key}")
    from apps.makerspaces.storage_keys_application_files import collect_application_file_keys
    collect_application_file_keys(makerspace, add)  # decision 989: applicants' private documents


def membership_private_key_sizes(makerspace):
    from apps.makerspaces.models import MemberCard

    from apps.makerspaces.models import MembershipApplicationFile

    sizes = {
        key: size or 0
        for key, size in MemberCard.objects.filter(makerspace=makerspace).exclude(photo_object_key="").values_list("photo_object_key", "photo_size_bytes")
    }
    sizes.update({key: size or 0 for key, size in MembershipApplicationFile.objects.filter(
        makerspace=makerspace).values_list("object_key", "actual_bytes")})  # decision 989
    return sizes


def membership_delete(makerspace, cursor):
    from apps.makerspaces.models import (
        InvitationRequest,
        MemberCard,
        MemberProfile,
        MakerspaceMembershipSettings,
        MembershipPlan,
        MembershipRequest,
        MembershipTerm,
    )

    # `MakerspaceMembership` itself is core RBAC state and is NEVER deleted here -- the
    # module gates community enrolment/content, not the roster (plan A7). Waivers and
    # both acceptance evidence types are core liability records and likewise survive.
    # Profiles go even though the membership stays: a profile is community content the
    # module owns, not the RBAC state the module deliberately leaves behind. Projects
    # cascade from the profile.
    profiles, profile_labels = _delete(
        MemberProfile.objects.filter(membership__makerspace=makerspace)
    )
    admission, admission_labels = _delete(
        MakerspaceMembershipSettings.objects.filter(makerspace=makerspace)
    )
    requests, request_labels = _delete(
        MembershipRequest.objects.filter(makerspace=makerspace)
    )
    # Cards go with the module: their QR codes are revoked so historic scans still resolve
    # as revoked, never as an unknown payload.
    from apps.boxes.models import QrCode
    from .module_purge_operations import previewing

    if not previewing():
        QrCode.objects.filter(
            makerspace=makerspace, target_type=QrCode.TargetType.MEMBER_CARD,
            status=QrCode.Status.ACTIVE,
        ).update(status=QrCode.Status.REVOKED)
    cards, card_labels = _delete(MemberCard.objects.filter(makerspace=makerspace))
    # Release 2 L3: member-card designs, their settings and the space-level approval switch.
    from apps.card_designs.models import CardApprovalSetting, CardDesign
    from apps.makerspaces.models import MemberCardSettings
    _designs, design_labels = _delete(CardDesign.objects.filter(makerspace=makerspace, domain="member_cards"))
    _settings, settings_labels = _delete(MemberCardSettings.objects.filter(makerspace=makerspace))
    _approval, approval_labels = _delete(CardApprovalSetting.objects.filter(makerspace=makerspace, group="membership"))
    from apps.card_designs.models_numbering import CardNumberCounter, CardNumberScheme
    _schemes, scheme_labels = _delete(CardNumberScheme.objects.filter(makerspace=makerspace))
    _counters, counter_labels = _delete(CardNumberCounter.objects.filter(makerspace=makerspace))
    card_labels = (card_labels | design_labels | settings_labels | approval_labels | scheme_labels
                   | counter_labels)
    # Terms before plans: a term PROTECTs its plan. Renewal Payment rows are money and
    # stay (the FK to them lives on the term side); the leads queue goes with the module.
    terms, term_labels = _delete(
        MembershipTerm.objects.filter(membership__makerspace=makerspace)
    )
    plans, plan_labels = _delete(MembershipPlan.objects.filter(makerspace=makerspace))
    leads, lead_labels = _delete(InvitationRequest.objects.filter(makerspace=makerspace))
    # Decision 223: guest passes ride the membership module; their charges (`Payment`) stay.
    from apps.makerspaces.guest_pass_purge import module_delete as guest_pass_delete
    guest_passes, guest_pass_labels = guest_pass_delete(makerspace)
    from apps.makerspaces.community_purge import module_delete as community_delete
    community_rows, community_labels = community_delete(makerspace)
    from apps.makerspaces.member_unit_purge import module_delete as unit_delete
    unit_rows, unit_labels = unit_delete(makerspace)
    return _counts(
        model_labels=(
            profile_labels | request_labels | card_labels | term_labels | plan_labels
            | lead_labels | admission_labels | guest_pass_labels | community_labels | unit_labels
        ),
        guest_passes=guest_passes,
        community_rows=community_rows,
        member_units=unit_rows,
        member_cards=cards,
        member_profiles=profiles,
        membership_requests=requests,
        membership_admission_settings=admission,
        membership_terms=terms,
        membership_plans=plans,
        invitation_requests=leads,
    )
