"""Write side of member projects and teammates (decisions 978-982).

The caller is always `request.user`; no body carries an owner or profile id. Editing is open to the
owner and to teammates (decision 981), publishing/unpublishing, deleting the project and managing the team is the owner's, and
a teammate may always remove themselves. Every write is audited with field names only, never content.
"""

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit import services as audit

from .account_profile import account_profile_for, lock_profile_spaces
from .models_account_profile import AccountProfile, AccountProject
from .models_showcase import MAX_TEAMMATES, ProjectTeammate

MAX_PROJECTS = 50
EDITABLE = ("title", "subtitle", "description", "tags", "links", "status", "started_on", "finished_on",
            "public_visible")


def editable_project(user, pk, *, lock=False):
    """The project if `user` owns it or is a teammate, else 404 (no oracle for other people's rows)."""
    allowed = AccountProject.objects.filter(Q(profile__user=user) | Q(teammates__user=user), pk=pk).exists()
    if not allowed:
        raise Http404
    # Locked by primary key alone: Postgres refuses FOR UPDATE together with the DISTINCT the access test needs.
    rows = AccountProject.objects.select_related("profile__user")
    if lock:
        rows = rows.select_for_update(of=("self",))
    return rows.get(pk=pk)


def require_owner(user, project):
    if project.profile.user_id != user.pk:
        raise PermissionDenied(gettext("Only the project owner can do this."))


@transaction.atomic
def create_project(user, data):
    lock_profile_spaces(user)
    profile = AccountProfile.objects.select_for_update().get(pk=account_profile_for(user).pk)
    if profile.projects.count() >= MAX_PROJECTS:
        raise ValidationError({"projects": gettext("At most 50 projects are allowed.")})
    position = profile.projects.count()
    # A new project starts as a draft unless the author publishes it in the same request.
    project = AccountProject.objects.create(
        profile=profile, position=position, **{**{"public_visible": False}, **{k: data[k] for k in EDITABLE if k in data}})
    audit.record(user, "member.project_created", target=user,
                 meta={"project_id": project.pk, "published": project.public_visible})
    return project


@transaction.atomic
def update_project(user, pk, data):
    project = editable_project(user, pk, lock=True)
    data = dict(data)
    if "public_visible" in data and project.profile.user_id != user.pk:
        # Teammates edit content; publishing or unpublishing the owner's project is the owner's call (REVIEW-984).
        if data["public_visible"] == project.public_visible:
            del data["public_visible"]  # an echoed, unchanged value is not a publish attempt
        else:
            require_owner(user, project)
    changed = [name for name in EDITABLE if name in data]
    for name in changed:
        setattr(project, name, data[name])
    project.save(update_fields=[*changed, "updated_at"])
    audit.record(user, "member.project_updated", target=user, meta={"project_id": project.pk, "fields": sorted(changed)})
    return project


@transaction.atomic
def delete_project(user, pk):
    from . import profile_images
    from .models_showcase import ProjectImage

    project = editable_project(user, pk)
    require_owner(user, project)
    profile = AccountProfile.objects.select_for_update().get(pk=project.profile_id)
    project = editable_project(user, pk, lock=True)
    for key in list(ProjectImage.objects.filter(project=project).values_list("image_key", flat=True)):
        profile_images._release(key)
    profile_images.clear_project_image(profile, project)
    project_id = project.pk
    project.delete()
    audit.record(user, "member.project_deleted", target=user, meta={"project_id": project_id})


def _resolve_person(data):
    from apps.accounts.models import User

    from .models_profiles import PublicHandle

    if data.get("account_id"):
        return User.objects.filter(pk=data["account_id"]).first()
    claim = PublicHandle.objects.filter(handle__iexact=data["handle"], user__isnull=False).select_related("user").first()
    return claim.user if claim else None


@transaction.atomic
def add_teammate(user, pk, data):
    """Add a person who shares an active space with the caller (decision 981: an adult is on it at once).

    Safeguards live in `showcase_teammate_consent`: the person is notified and can leave for good, the owner is rate
    limited, and a minor is only ever invited."""
    from . import showcase_teammate_consent as consent
    from .account_profile_minors import shares_space
    from .account_profile_read import account_is_listable

    person = _resolve_person(data)
    if person is not None:
        lock_profile_spaces(person)  # the person's profile may be created below, after the project row is locked
    project = editable_project(user, pk, lock=True)
    require_owner(user, project)
    # One answer for "no such person", "not in your spaces" and "hidden profile": no directory oracle.
    if (person is None or person.pk == user.pk or not account_is_listable(person)
            or not shares_space(person, user)):
        raise ValidationError({"account_id": gettext("That person cannot be added.")})
    profile = AccountProfile.objects.filter(user=person).first()
    if profile is not None and not profile.is_visible:
        raise ValidationError({"account_id": gettext("That person cannot be added.")})
    if person.pk == project.profile.user_id:
        raise ValidationError({"account_id": gettext("That person cannot be added.")})
    consent.refuse_add(user, person)
    if project.teammates.count() >= MAX_TEAMMATES and not project.teammates.filter(user=person).exists():
        raise ValidationError({"account_id": gettext("At most 20 teammates are allowed.")})
    if project.teammates.filter(user=person).exists():
        return project
    consent.enforce_rate_limit(user)
    if consent.is_minor(person):
        consent.invite_minor(user, project, person)
        return project
    account_profile_for(person)  # so the project has a profile to list on from the first read
    row, created = ProjectTeammate.objects.get_or_create(project=project, user=person, defaults={"added_by": user})
    if created:
        audit.record(user, "member.project_teammate_added", target=person, meta={"project_id": project.pk})
    return project


@transaction.atomic
def remove_teammate(user, pk, teammate_user_id):
    project = editable_project(user, pk, lock=True)
    if teammate_user_id != user.pk:
        require_owner(user, project)
    row = ProjectTeammate.objects.filter(project=project, user_id=teammate_user_id).first()
    if row is None:
        raise Http404
    row.delete()
    if teammate_user_id == user.pk:
        from .showcase_teammate_consent import block_owner
        block_owner(project.profile.user_id, user)  # leaving is final until the person lifts the block
    audit.record(user, "member.project_teammate_removed", target=user,
                 meta={"project_id": project.pk, "self": teammate_user_id == user.pk})
    return project

