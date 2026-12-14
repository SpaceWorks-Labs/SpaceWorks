"""Decisions 978-982: ids, kinds and field names only, never a project's text, a skill name or a person's words."""

from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("member.project_created", gettext_noop("Project created"), ("project_id", "published")),
    P("member.project_updated", gettext_noop("Project updated"), ("project_id", "fields")),
    P("member.project_deleted", gettext_noop("Project deleted"), ("project_id",)),
    P("member.project_teammate_added", gettext_noop("Project teammate added"), ("project_id",)),
    P("member.project_teammate_removed", gettext_noop("Project teammate removed"), ("project_id", "self")),
    P("member.project_image_changed", gettext_noop("Project image changed"), ("project_id", "what")),
    P("member.project_invite_sent", gettext_noop("Project teammate invited"), ("project_id",)),
    P("member.project_invite_accepted", gettext_noop("Project teammate invitation accepted"), ("project_id",)),
    P("member.project_invite_declined", gettext_noop("Project teammate invitation declined"), ("project_id",)),
    P("member.project_invite_cancelled", gettext_noop("Project teammate invitation cancelled"), ("project_id",)),
    P("member.project_block_lifted", gettext_noop("Project invitation block lifted"), ("owner_id",)),
    P("showcase.skill_hidden", gettext_noop("Member skill hidden from the directory"), ("membership_id",)),
    P("showcase.skill_restored", gettext_noop("Member skill shown in the directory again"), ()),
    P("showcase.project_hidden", gettext_noop("Project hidden from the gallery"), ("project_id",)),
    P("showcase.project_restored", gettext_noop("Project shown in the gallery again"), ()),
)
