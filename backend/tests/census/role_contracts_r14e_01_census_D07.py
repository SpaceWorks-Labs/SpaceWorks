"""R14 lane E shard 01 (D07 area lane E): card_designs and the makerspaces public-stats settings, read from each handler.

* Event badges (`views_badges`): `_badge_design` = `design_for` + `require_edit`. An event-card design is editable through
  `event_authority.can(EDIT_DETAILS)`, whose first clause for a tenant role is `rbac.can(MANAGE_EVENTS)` (`can_manage_grants`);
  standing without it is 403 (`design_for` -> `deny_local`), and an out-of-space actor gets 404. Module gates: `events` +
  `events.badge_designer`.
* `CardDesignHolderValuesView`: the same pair on a MEMBER-card design, `MANAGE_MEMBER_CARDS`.
* Card jobs (`views_jobs`): `jobs.get_any` -> `visible_to` is the REQUESTER (plus the platform superadmin, outside the catalogue
  roles). No tenant action gates the route, so the row is `requester_only` (`adapters/d07_kinds_r14e`): the requester is admitted,
  every other staff role gets the uniform 404 of a job that is not theirs, a role with no staff action the surface 403.
* Bulk photo batches (`views_photo_batch`): `photo_batch_holders.authorise` by the batch's kind; the census batch is a
  `member_card` batch, whose gate is `views_member_memberships._makerspace` = local visibility + `can(MANAGE_MEMBER_CARDS)`
  (403 with standing), then the `membership` module.
* `OrganizationMemberCardDesignView`: `org_default.organization_for` -> `can_manage` = `scope_by_action(MANAGE_MEMBER_CARDS)`
  over EVERY space the organisation owns. PRODUCT DEFECT (reported, row left red): a role with standing in the owned space
  but without MANAGE_MEMBER_CARDS gets `NotFound` (`org_default.py:48-49`), where decision 593(1) wants 403.
* `PublicStatsSettingsView`: `space()` is `scope_by_visibility_or_action(MANAGE_MAKERSPACE)`, i.e. local visibility (every role
  with standing), so a read is `standing_only` (already classified in r9 shard b); a write goes through `public_stats_settings_writes.save_config`, whose first
  key is checked by `settings_authority.decide` for the page-wide module `public_site` (Space Manager only, no delegate).
"""
_C = "apps.card_designs."
_EVENTS = (("all", ("manage_events",)),)
_CARDS = (("all", ("manage_member_cards",)),)
_REQUESTER = (("requester_only", ()),)

ROWS = (
    (_C + "views_badges", "CardDesignBadgeConvertView", "POST", _EVENTS),
    (_C + "views_badges", "CardDesignBadgeExportView", "GET", _EVENTS),
    (_C + "views_badges", "CardDesignBadgeImportView", "POST", _EVENTS),
    (_C + "views_history", "CardDesignHolderValuesView", "GET", _CARDS),
    (_C + "views_jobs", "CardJobDetailView", "GET", _REQUESTER),
    (_C + "views_jobs", "CardJobCancelView", "POST", _REQUESTER),
    (_C + "views_jobs", "CardJobResultView", "GET", _REQUESTER),
    (_C + "views_org_default", "OrganizationMemberCardDesignView", "GET POST", (("filter", ("manage_member_cards",)),)),
    (_C + "views_photo_batch", "PhotoBatchCreateView", "POST", _CARDS),
    (_C + "views_photo_batch", "PhotoBatchView", "GET DELETE", _CARDS),
    (_C + "views_photo_batch", "PhotoBatchFilesView", "POST", _CARDS),
    (_C + "views_photo_batch", "PhotoBatchItemView", "PATCH", _CARDS),
    (_C + "views_photo_batch", "PhotoBatchApplyView", "POST", _CARDS),
    # 1290 sweep: a writer without any widget grant fails the pre-body gate before L17 checks individual fields; backend/apps/makerspaces/public_stats_settings_views.py:49-56 and public_stats_capabilities.py:30-37
    ("apps.makerspaces.public_stats_settings_views", "PublicStatsSettingsView", "PUT PATCH",
     (("all", ("manage_makerspace",)), ("settings_authority", ("public_site",)))),
)
