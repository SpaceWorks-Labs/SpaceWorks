"""R6 lane A shard 01: card_designs (rows read from the real gates; the gates are SHARED helpers, one rule per helper).

* Design-addressed routes: `authority.design_for` admits `can_edit` (member-card design: MANAGE_MEMBER_CARDS) OR
  `can_approve` (APPROVE_CARD_DESIGNS), else `deny_local` (403 with standing, after the domain switch; 404 without any
  standing; this round's 593(1) fix - it was a flat 404). `require_edit` then demands `can_edit` again (403): every
  mutating/rendering route is therefore `all manage_member_cards`, the read-only revision/calibration routes are `any`.
  The census fixture design is a member-card design in the home space; event / programme / staff-card designs gate on their
  own authority (`can_edit` branches) and are exercised by their own domains' routes, not by this fixture.
* `authority.space_for` (member-card list/create/jobs/preview/title cards): now `gate_local_action(MANAGE_MEMBER_CARDS,
  before=module guard)` instead of a bare `scope_by_action` 404 (derived rows regenerate to `all`).
* Template routes: `template_access.space_for` = ANY of MANAGE_MEMBER_CARDS / MANAGE_ID_PROGRAMMES / MANAGE_EVENTS else
  `deny_local` (already 403); a design-bound step adds `can_edit`.
* Staff-card routes: `staff_card_access.space_for/card_for` = `can_manage` = ANY of MANAGE_MEMBER_CARDS / MANAGE_STAFF,
  `deny_local` with the staff_cards capability guard first.
* Programme-card staff photo: `id_programmes.access.card_for(MANAGE)` = VIEW then MANAGE (R4 shard 01).
* Approval levels GET: `views_approval._space` = ANY of APPROVE_CARD_DESIGNS / MANAGE_MEMBER_CARDS, `deny_local`.
* Cutouts: a member card resolves through `member_card_admin_views_l3._card` (`gate_local_action(MANAGE_MEMBER_CARDS)`), a
  staff card through `staff_card_access.card_for` (`can_manage`).
Left as named gaps (not expressible here): card jobs (requester-only `visible_to`), badge designer routes (event-card
design only, 404 otherwise), photo batches (kind-dependent authority from the body), org default design
(organisation-derived), card verification staff panel (token-dependent), event-card cutouts (organiser authority),
approval levels PUT (settings authority).
"""
_EDIT = (("all", ("manage_member_cards",)),)
_READ = (("any", ("manage_member_cards", "approve_card_designs")),)
_TEMPLATES = (("any", ("manage_member_cards", "manage_id_programmes", "manage_events")),)
_STAFF = (("any", ("manage_member_cards", "manage_staff")),)
_PROGRAMME_MANAGE = (("all", ("view_id_programmes",)), ("all", ("manage_id_programmes",)))
_C = "apps.card_designs."

ROWS = (
    (_C + "views_designs", "CardTemplateListView", "GET", _EDIT),
    (_C + "views_designs", "CardDesignDetailView", "GET", _READ),
    (_C + "views_designs", "CardDesignDetailView", "PUT DELETE", _EDIT),
    (_C + "views_design_actions", "CardDesignPublishView", "POST", _EDIT),
    (_C + "views_design_actions", "CardDesignSubmitView", "POST", _EDIT),
    (_C + "views_design_actions", "CardDesignResetView", "POST", _EDIT),
    (_C + "views_design_actions", "CardDesignExportView", "GET", _EDIT),
    (_C + "views_design_actions", "CardDesignImportView", "POST", _EDIT),
    (_C + "views_design_actions", "CardDesignPreviewView", "POST", _EDIT),
    (_C + "views_history", "CardDesignRevisionListView", "GET", _READ),
    (_C + "views_history", "CardDesignRevisionDetailView", "GET", _READ),
    (_C + "views_history", "CardDesignCalibrationView", "GET", _READ),
    (_C + "views_history", "CardDesignRestoreView", "POST", _EDIT),
    (_C + "views_history", "CardDesignHolderListView", "GET", _EDIT),
    (_C + "views_archive", "CardDesignArchiveView", "POST", _EDIT),
    (_C + "views_archive", "CardDesignUnarchiveView", "POST", _EDIT),
    (_C + "views_library", "CardAssetLibraryView", "GET", _EDIT),
    (_C + "views_library", "CardAssetDeleteView", "DELETE", _EDIT),
    (_C + "views_library", "CardBrandKitView", "GET", _EDIT),
    (_C + "views_library", "CardCsvMergeView", "POST", _EDIT),
    (_C + "views_library", "CardBarcodeView", "POST", _EDIT),
    (_C + "views_assets", "CardAssetUploadView", "POST", _EDIT),
    (_C + "views_assets", "CardAssetFinalizeView", "POST", _EDIT),
    (_C + "views_assets", "CardAssetContentView", "GET", _EDIT),
    (_C + "views_assets", "CardFontListView", "GET", _EDIT),
    (_C + "views_assets", "CardFontPrepareView", "POST", _EDIT),
    (_C + "views_assets", "CardFontFileView", "GET", _EDIT),
    (_C + "views_templates", "CardDesignApplyTemplateView", "POST", _EDIT),
    (_C + "views_templates", "CardTemplateCollectionView", "GET", _TEMPLATES),
    (_C + "views_templates", "CardTemplateBuiltinView", "GET", _TEMPLATES),
    (_C + "views_templates", "CardTemplateImportView", "POST", _TEMPLATES),
    (_C + "views_templates", "CardTemplateDetailView", "GET PATCH DELETE", _TEMPLATES),
    (_C + "views_templates", "CardTemplateDuplicateView", "POST", _TEMPLATES),
    (_C + "views_templates", "CardTemplateExportView", "GET", _TEMPLATES),
    (_C + "views_staff_cards", "StaffCardListView", "GET POST", _STAFF),
    (_C + "views_staff_cards", "StaffCardBulkIssueView", "POST", _STAFF),
    (_C + "views_staff_cards", "StaffCardDetailView", "GET", _STAFF),
    (_C + "views_staff_cards", "StaffCardReissueView", "POST", _STAFF),
    (_C + "views_staff_cards", "StaffCardRevokeView", "POST", _STAFF),
    (_C + "views_staff_card_output", "StaffCardSettingsView", "GET PUT", _STAFF),
    (_C + "views_staff_card_output", "StaffCardDesignView", "GET", _STAFF),
    (_C + "views_staff_card_output", "StaffCardJobListView", "GET POST", _STAFF),
    (_C + "views_staff_card_output", "StaffCardPrintFaceView", "GET", _STAFF),
    (_C + "views_staff_card_output", "StaffCardDownloadView", "GET", _STAFF),
    (_C + "views_staff_card_preview", "StaffCardSheetPreviewView", "POST", _STAFF),
    (_C + "views_approval", "CardApprovalLevelsView", "GET", (("any", ("approve_card_designs", "manage_member_cards")),)),
    (_C + "views_cutout", "MemberCardCutoutView", "GET POST PATCH DELETE", _EDIT),
    (_C + "views_cutout", "StaffCardCutoutView", "GET POST PATCH DELETE", _STAFF),
    (_C + "views_staff_photo", "ProgrammeCardStaffPhotoView", "POST PUT", _PROGRAMME_MANAGE),
)
