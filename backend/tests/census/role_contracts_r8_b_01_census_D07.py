"""R8 lane B shard 01 (apps m-z): rows read from each handler's real authority code (CENSUS-D07-CLOSE, round 8).

Product fixes made for these rows (593(1)/733: staff standing without the action is exactly 403, a stranger keeps 404):
* `machines/consumable_profile_services.space_and_type` (type setup, type documents, type consumables, consumable stock
  options, template apply on an existing type): a space the actor holds no machine authority in is `deny_local`, after the
  `machines` module guard. A type outside a scoped reader's links is still a 404 (INVARIANTS "Machine scoping").
* `machines/views_consumable_profiles._manager_space` (template list/save/delete): the read admits MANAGE_MACHINES first
  (the Space Manager holds it), the write stays Space-Manager-identity only; standing without either is 403, not 404.
* `payments/views_area_queue._space` (own-area queue, summary, claims): an actor who owns no charge type is `deny_local`.
* `warranty/views.MachineWarrantyView._machine`: a machine the actor cannot manage is `deny_local` (403 with standing, after
  the `machines.warranty` capability switch), no longer a flat 404.

Rows whose clause is decided by the fixture subject (the item kind, the report key, the pricing domain, the warranty host,
the claim's charge type) are NOT written here: the census cannot set those subjects, so a row would be a guess.
"""
_M = ("manage_machines",)
_DIRECTORY = ("manage_machines", "edit_inventory", "manage_bookings")  # repairs/areas.manages_any (MANAGER_ACTION values)
_PROCUREMENT = ("manage_makerspace", "edit_inventory", "manage_printing")  # procurement/access.viewable_kinds
# area_queue.owned_subject_types: VIEW_FINANCE (everything) or any SUBJECT_ACTIONS value outside donations/sponsorship.
_AREA_QUEUE = ("view_finance", "manage_machines", "manage_bookings", "manage_events", "manage_makerspace",
               "manage_members", "issue_request", "return_request", "manage_shop")
_MC = "apps.machines."

ROWS = (
    (_MC + "views_type_setup", "TypeSetupView", "GET PATCH", (("all", _M),)),
    # 1290 sweep: applying defaults requires both type management and booking rule authority; backend/apps/machines/views_type_setup.py:95-103 and backend/apps/bookings/services_rules.py:76-81
    (_MC + "views_type_setup", "TypeBookingDefaultsApplyView", "POST", (("all", _M), ("all", ("manage_bookings",)))),  # 1273 lane 5: rbac.can records one action per call: machine gate (space_and_type) then bookings.booking_authority.require_tenant in update_booking_rules
    (_MC + "views_type_setup", "TypeDocumentsView", "GET POST", (("all", _M),)),
    (_MC + "views_type_setup", "TypeDocumentPresignView", "POST", (("all", _M),)),
    (_MC + "views_type_setup", "TypeDocumentDetailView", "GET DELETE", (("all", _M),)),
    (_MC + "views_consumable_profiles", "TypeConsumablesView", "GET POST", (("all", _M),)),
    (_MC + "views_consumable_profiles", "TypeConsumableDetailView", "PATCH DELETE", (("all", _M),)),
    (_MC + "views_consumable_stock", "TypeConsumableStockOptionsView", "GET", (("all", _M),)),
    (_MC + "views_consumable_profiles", "TemplateListView", "GET", (("all", _M),)),
    (_MC + "views_consumable_profiles", "TemplateListView", "POST", (("identity", ()),)),
    (_MC + "views_consumable_profiles", "TemplateDetailView", "DELETE", (("identity", ()),)),
    # managed_space: gate_local_action(MANAGE_MAKERSPACE) (403 after the module + feature gates), then Space Manager identity.
    (_MC + "views_materials", "MaterialDetailView", "GET PATCH DELETE", (("all", ("manage_makerspace",)), ("identity", ()))),
    ("apps.warranty.views", "MachineWarrantyView", "GET", (("machine", _M),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianListView", "GET POST", (("any", _DIRECTORY),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianDetailView", "GET PATCH DELETE", (("any", _DIRECTORY),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianConsentView", "POST", (("any", _DIRECTORY),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianOptInLinkView", "POST", (("any", _DIRECTORY),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianDefaultsView", "GET", (("any", _DIRECTORY),)),
    ("apps.maintenance.repairs.views_contacts", "TechnicianCandidatesView", "GET", (("any", _DIRECTORY),)),
    ("apps.procurement.views_items", "ToBuyListCreateView", "POST", (("any", _PROCUREMENT),)),
    ("apps.procurement.views_items_export", "ToBuyExportView", "GET", (("any", _PROCUREMENT),)),
    ("apps.procurement.views_machine_types", "ToBuyMachineTypeOptionsView", "GET", (("any", _PROCUREMENT),)),
    ("apps.payments.views_area_queue", "AreaQueueListView", "GET", (("any", _AREA_QUEUE),)),
    ("apps.payments.views_area_queue", "AreaQueueSummaryView", "GET", (("any", _AREA_QUEUE),)),
    ("apps.payments.views_area_queue", "AreaClaimListView", "GET", (("any", _AREA_QUEUE),)),
    # WorkOrderListView.get: scope_by_makerspace (standing, else 404); `visible()` only narrows the rows per area action.
    ("apps.maintenance.views_work_orders", "WorkOrderListView", "GET", (("standing_only", ()),)),
    # _stocktake_for_action(EDIT_INVENTORY): the same helper as StocktakeCompleteView (its derived row).
    ("apps.operations.views_stocktake", "StocktakeResolveScanView", "POST",
     (("all", ("edit_inventory",)), ("filter", ("edit_inventory",)))),
)
