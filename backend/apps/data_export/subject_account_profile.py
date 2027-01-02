"""The member's own global profile in their subject-access export (SECURITY-REVIEW M17, decision 336f).

The four account-profile models are account-level data, so they are OMITTED from every tenant
dataset (`classification_account_profile`) and no per-space dataset can carry them. A person's
right of access still covers them: this adds them to the person's own subject export as a separate
`account_profile/` section, built from the requester alone -- never another person's row, never an
object key (photo bytes are outside every subject export, see the manifest's omissions).
"""

from django.forms.models import model_to_dict

PROFILE_EXCLUDED = ("id", "user", "avatar_key", "merged_from_legacy", "open_notice_pending")
CHILD_EXCLUDED = ("id", "profile", "image_key")


def _plain(instance, excluded):
    data = model_to_dict(instance, exclude=excluded)
    # `editable=False` fields are skipped by model_to_dict; the consent stamp is the person's own record.
    for name in ("public_consented_at", "public_reconfirm_pending", "created_at", "updated_at"):
        if hasattr(instance, name) and name not in excluded:
            data[name] = getattr(instance, name)
    return data


def _teamships(user):
    from apps.makerspaces.models_showcase import ProjectTeammate

    return [{"project_title": row.project.title, "added_at": row.added_at}
            for row in ProjectTeammate.objects.filter(user=user).select_related("project")]


def account_profile_records(user):
    """`{section: [rows]}` for the requester's own global profile; every section empty when there is none."""
    from apps.makerspaces.models_account_profile import AccountProfile
    from apps.makerspaces.models_profiles import PublicHandle
    from apps.makerspaces.models_showcase import ProjectImage

    profile = AccountProfile.objects.filter(user_id=user.pk).first()
    from apps.accounts.models_profile_photo import AccountProfilePhoto

    photo = AccountProfilePhoto.objects.filter(user_id=user.pk).first()
    # JOIN-D: the account-level photo is the person's own data; the export names it and its consent, never the bytes.
    photo_rows = [] if photo is None else [{
        "content_type": photo.content_type, "size_bytes": photo.size_bytes, "width_px": photo.width_px,
        "height_px": photo.height_px, "consent_at": photo.consent_at, "consent_version": photo.consent_version,
        "consent_locale": photo.consent_locale,
        "crop": None if photo.crop_x is None else {
            "x": photo.crop_x, "y": photo.crop_y, "width": photo.crop_width, "height": photo.crop_height},
        "created_at": photo.created_at, "updated_at": photo.updated_at,
    }]
    if profile is None:
        return {"profile": [], "projects": [], "timeline": [], "achievements": [], "profile_photo": photo_rows,
                "project_gallery": [], "project_teamships": _teamships(user)}
    row = _plain(profile, PROFILE_EXCLUDED)
    row["handle"] = PublicHandle.objects.filter(user_id=user.pk).values_list("handle", flat=True).first()
    return {
        "profile": [row],
        "projects": [_plain(p, CHILD_EXCLUDED) for p in profile.projects.order_by("position", "pk")],
        "timeline": [_plain(e, CHILD_EXCLUDED) for e in profile.timeline.order_by("order", "pk")],
        "achievements": [_plain(a, CHILD_EXCLUDED) for a in profile.achievements.order_by("order", "pk")],
        "profile_photo": photo_rows,
        # Decisions 978-982: gallery captions of own projects and the projects the person was added to.
        "project_gallery": [{"project_title": image.project.title, "caption": image.caption, "position": image.position}
                            for image in ProjectImage.objects.filter(project__profile=profile).select_related("project")],
        "project_teamships": _teamships(user),
    }
