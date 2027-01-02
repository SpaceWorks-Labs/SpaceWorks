from urllib.parse import urlsplit

from django.utils.crypto import get_random_string

from apps.makerspaces.capabilities import default_enabled_features
from apps.makerspaces.module_registry import default_enabled_module_keys
from apps.makerspaces.validators import DEFAULT_PRESENCE_PRESETS


def generate_publishable_key():
    return f"pk_{get_random_string(32)}"


def generate_domain_verification_token():
    return f"dv_{get_random_string(48)}"


def generate_public_code():
    return get_random_string(4, allowed_chars="ABCDEFGHJKLMNPQRSTUVWXYZ23456789")


def normalize_frontend_domain(value):
    """Reduce a pasted domain/URL/origin to a bare lowercase host (or None).

    A staff member may paste `https://alpha.example/admin`; storing that raw would
    make the origin helpers build `https://https://alpha.example`. Extract just the
    host so `frontend_domain` is always a bare hostname.
    """
    raw = (value or "").strip().lower()
    if not raw or any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parsed = urlsplit(raw if "://" in raw else f"//{raw}")
    except ValueError:
        return None
    return (parsed.hostname or "") or None


# Derived from the module registry -- kept as a module-level name because the
# /control/ form and several tests import it. Add a module in module_registry.py.
DEFAULT_ENABLED_MODULES = default_enabled_module_keys()


def default_enabled_modules():
    # Referenced by migration 0009 as a JSONField default, so this import path is
    # load-bearing and must keep resolving. Returns a fresh list every call.
    return default_enabled_module_keys()


def default_theme_config():
    return {
        "mode": "light",
        "primary_color": "",
        "accent_color": "",
        "logo_url": "",
    }


def default_branding_config():
    return {
        "display_name": "",
        "support_email": "",
        "support_url": "",
    }


def presence_presets(makerspace):
    """Configured presence lengths, with an empty configuration using the defaults."""
    return makerspace.presence_preset_minutes or list(DEFAULT_PRESENCE_PRESETS)


from apps.makerspaces.models_makerspace import Makerspace  # noqa: E402,F401
from apps.makerspaces.models_memberships import MakerspaceMembership  # noqa: E402,F401
from apps.makerspaces.models_additional_roles import MembershipAdditionalRole  # noqa: E402,F401
from apps.makerspaces.models_roles import (  # noqa: E402,F401
    MakerspaceRole,
    MakerspaceWaiver,
    MembershipRequest,
    SubdomainRequest,
)
from apps.makerspaces.models_profiles import (  # noqa: E402,F401
    MemberProfile,
    MemberProject,
    PublicHandle,
    PublicHandleRedirect,
    ProfileTimelineEntry,
)
from apps.makerspaces.models_account_profile import (  # noqa: E402,F401
    AccountProfile,
    AccountProject,
    AccountTimelineEntry,
    ProfileAchievement,
)
from apps.makerspaces.models_showcase import (  # noqa: E402,F401
    ProjectImage, ProjectInvite, ProjectTeammate, ShowcaseHide, TeammateBlock)
from apps.makerspaces.models_member_cards import MemberCard  # noqa: E402,F401
from .models_page_cleanup import PublicPageObjectCleanup  # noqa: E402,F401
from apps.makerspaces.models_public_pages import (  # noqa: E402,F401
    MakerspacePublicPage, MakerspacePublicPageRevision, MakerspacePublicPageAsset,
    MakerspacePublicPageRevisionAsset, MakerspacePublicPageRevisionMember,
)
from apps.makerspaces.models_membership_plans import (  # noqa: E402,F401
    MembershipPlan,
    MembershipTerm,
)
from apps.makerspaces.models_membership_terms import MembershipTermStatusEvent  # noqa: E402,F401
from apps.makerspaces.models_membership_records import (  # noqa: E402,F401
    MembershipRecord, MembershipTitle, MembershipTitleAssignment,
)
from apps.makerspaces.models_membership_privacy import (  # noqa: E402,F401
    MembershipConsent, MembershipErasureRequest,
)
from apps.makerspaces.models_membership_invites import MembershipInviteLink  # noqa: E402,F401
from apps.makerspaces.models_membership_imports import (  # noqa: E402,F401
    ImportedMember, MembershipImportBatch,
)
from apps.makerspaces.models_membership_summary import MembershipSummaryOptOut  # noqa: E402,F401
from apps.makerspaces.models_admission import (  # noqa: E402,F401
    MakerspaceMembershipSettings,
    MembershipVouch,
)
from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy  # noqa: E402,F401
from apps.makerspaces.models_guest_passes import (  # noqa: E402,F401
    DayPassProduct,
    GuestPass,
    GuestPassPolicy,
)
from apps.makerspaces.models_guest_invites import GuestPassInvite  # noqa: E402,F401
from apps.makerspaces.models_community_policy import CommunityPolicy  # noqa: E402,F401
from apps.makerspaces.models_member_units import (  # noqa: E402,F401
    ImportedMemberUnit, MemberUnit, MemberUnitSettings, MembershipRequestUnit, MembershipUnit, PlanUnit,
    StaffUnitScope,
)
from apps.makerspaces.models_minors import (  # noqa: E402,F401
    GuardianConsent,
    GuardianConsentTerms,
    MinorProfile,
)
from apps.makerspaces.models_volunteer import VolunteerCredit, VolunteerHourEntry  # noqa: E402,F401
from apps.makerspaces.models_membership_freeze import MembershipFreeze  # noqa: E402,F401
from apps.makerspaces.models_lost_found import LostFoundItem  # noqa: E402,F401
from apps.makerspaces.models_space_packs import SpacePackProfile  # noqa: E402,F401
from apps.makerspaces.models_invitation_requests import (  # noqa: E402,F401
    InvitationRequest,
)
from apps.makerspaces.models_archive_requests import (  # noqa: E402,F401
    MakerspaceArchiveRequest,
)
from apps.makerspaces.models_imports import (  # noqa: E402,F401
    ImportedUserReconciliation,
    PendingImportedMembership,
)
from apps.makerspaces.models_stations import (  # noqa: E402,F401
    Station,
    StationCredential,
)
from apps.makerspaces.models_station_leases import (  # noqa: E402,F401
    StationOperatorLease,
    StationSessionRevocation,
)
from apps.makerspaces.models_security import MakerspaceSecurityLock, MakerspaceSecurityPolicy  # noqa: E402,F401
from apps.makerspaces.models_settings_authority import (  # noqa: E402,F401
    ModuleSettingLock,
    ModuleSettingsGrant,
)
from .models_storage_reservations import StorageQuotaReservation  # noqa: E402,F401

# Release 2 L3: member-card settings (auto-issue, email on issue, public check page).
from apps.makerspaces.models_member_card_settings import MemberCardSettings  # noqa: E402,F401

# Decision 989: the private store behind application-form file questions.
from apps.makerspaces.models_application_files import MembershipApplicationFile  # noqa: E402,F401
from .models_purge_receipts import TenantPurgeObjectReceipt  # noqa: E402,F401
