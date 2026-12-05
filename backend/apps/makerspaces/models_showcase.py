"""Projects and skills on the account-level member profile (decisions 978-982).

Everything here EXTENDS the existing profile -- there is no parallel profile:

* `AccountProject` (in `models_account_profile`) gained a progress `status` and two dates. Its
  `public_visible` flag is now read as "published": there is no per-project audience setting
  (decision 980), a project is either live on the profile or still a draft.
* `ProjectImage` is the project's gallery; the banner stays `AccountProject.image_key`.
* `ProjectTeammate` shares a project with the people who built it (decision 981): the project then
  also lists on each teammate's profile, and a teammate may edit it. An adult is added at once but is told, can leave, and cannot be re-added after leaving; a minor is invited (`ProjectInvite`).
* `ShowcaseHide` is the ONE tenant-scoped model: a staff moderation mark that hides one member's
  skill or one project from THIS space's directory and gallery. It never touches the account row,
  because an account-level profile must not be editable by the staff of one of several spaces.

`ProjectImage` and `ProjectTeammate` are account-level data (omitted from tenant exports, like the
rest of the profile). Skills have no model: they are the member's self-declared
`AccountProfile.skills` list, read by `showcase_skills`.
"""

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy

MAX_GALLERY_IMAGES = 12
MAX_TEAMMATES = 20


class ProjectImage(models.Model):
    project = models.ForeignKey("makerspaces.AccountProject", on_delete=models.CASCADE, related_name="gallery")
    image_key = models.CharField(max_length=500)
    caption = models.CharField(max_length=200, blank=True, default="")
    position = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("position", "id")


class ProjectTeammate(models.Model):
    project = models.ForeignKey("makerspaces.AccountProject", on_delete=models.CASCADE, related_name="teammates")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_teamships")
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="+")
    added_at = models.DateTimeField(auto_now_add=True)
    # The in-app notice: null until the person has seen that they were put on this project.
    seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("added_at", "id")
        constraints = [models.UniqueConstraint(fields=("project", "user"), name="project_teammate_unique")]


class ProjectInvite(models.Model):
    """A pending teammate invitation: a minor is never added at once (SECURITY-REVIEW-JOIN F-4).

    It is not a teammate, so no read path lists the project on their profile until they accept (and, for a minor,
    until every space that recorded them as one holds a current guardian consent).
    """

    project = models.ForeignKey("makerspaces.AccountProject", on_delete=models.CASCADE, related_name="invites")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_invites")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(fields=("project", "user"), name="project_invite_unique")]


class TeammateBlock(models.Model):
    """`person` left (or declined) a project of `owner`: the owner can no longer add them. The person lifts it."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teammate_blocks_set")
    person = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="teammate_blocks")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")
        constraints = [models.UniqueConstraint(fields=("owner", "person"), name="teammate_block_unique")]


class ShowcaseHide(models.Model):
    """Staff hid one member's skill (`skill_key` + `membership`) or one project (`project_id`) in this space."""

    class Kind(models.TextChoices):
        SKILL = "skill", gettext_lazy("Skill")
        PROJECT = "project", gettext_lazy("Project")

    makerspace = models.ForeignKey("makerspaces.Makerspace", on_delete=models.CASCADE, related_name="showcase_hides")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    membership = models.ForeignKey("makerspaces.MakerspaceMembership", null=True, blank=True,
                                   on_delete=models.CASCADE, related_name="showcase_hides")
    skill_key = models.CharField(max_length=60, blank=True, default="")
    # A bare id, not an FK: the project is account-level data and must never be blocked by, or block,
    # a tenant row. A hide whose project is gone simply matches nothing.
    project_id = models.PositiveBigIntegerField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, default="")
    hidden_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("makerspace", "membership", "skill_key"),
                                    condition=models.Q(kind="skill"), name="showcase_hide_skill_unique"),
            models.UniqueConstraint(fields=("makerspace", "project_id"),
                                    condition=models.Q(kind="project"), name="showcase_hide_project_unique"),
            models.CheckConstraint(condition=(
                models.Q(kind="skill", membership__isnull=False, project_id__isnull=True)
                & ~models.Q(skill_key="")
            ) | models.Q(kind="project", project_id__isnull=False, membership__isnull=True, skill_key=""),
                name="showcase_hide_shape"),
        ]
