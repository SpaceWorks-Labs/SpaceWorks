import type { AreaRegistry } from "./types";

/** UI-EDIT-A edit flows for inventory (decisions 1121-1123). A pending entry is a known gap; map its states and lower the ceiling. */
export const registry: AreaRegistry = {
  area: "inventory",
  owner: "UI-EDIT-A",
  owns: [
    "features/staff/shelf/",
    "features/staff/WarrantySection.tsx",
    "features/staff/EquipmentSubjectReport.tsx",
    "features/staff/panels/AssetEditForm.tsx",
    "features/staff/panels/BulkImport.tsx",
    "features/staff/panels/Categories.tsx",
    "features/staff/panels/ConsumablesPanel.tsx",
    "features/staff/panels/ContainerCreateModal.tsx",
    "features/staff/panels/ContainerDetail.tsx",
    "features/staff/panels/InventoryPanelParts.tsx",
    "features/staff/panels/InventoryWorkspace.tsx",
    "features/staff/panels/MarkBoughtDialog.tsx",
    "features/staff/panels/ProcurementMoveModal.tsx",
    "features/staff/panels/ProcurementPanel.tsx",
    "features/staff/panels/ProcurementReceipts.tsx",
    "features/staff/panels/QrLabelPrinterSend.tsx",
    "features/staff/panels/RefillConsumableDialog.tsx",
    "features/staff/panels/ReorderSuggestions.tsx",
    "features/staff/panels/ScannerUnknownCode.tsx",
    "features/staff/panels/StocktakeCountSection.tsx",
    "features/staff/panels/StocktakeDiscipline.tsx",
    "features/staff/panels/StocktakeSessionPanel.tsx",
    "features/staff/panels/TrackingConversionDialog.tsx",
    "features/staff/panels/VendorsPanel.tsx",
    "features/staff/panels/useInventoryArchive.ts",
    "features/staff/panels/useQrBatchBuilder.ts",
    "features/staff/panels/useStaffScanner.ts",
    "features/staff/panels/useStockTransfer.ts",
    "features/inventory/NotifyWhenBack.tsx",
    "features/inventory/WaitlistJoin.tsx",
    "features/inventory/useContactRequest.ts",
    "features/inventory/PublicRequestPanel.tsx",
    "features/inventory/PublicSelfCheckoutPage.tsx",
    "features/inventory/PublicToolScanPanel.tsx",
    "features/inventory/MachineIntakeForm.tsx",
    "features/inventory/EventRegistrationForm.tsx",
    "features/inventory/PublicEventDetailPage.tsx",
    "features/inventory/PublicEventFeedbackPage.tsx",
  ],
  pendingCeiling: 0,
  flows: {
    "features/inventory/PublicEventFeedbackPage.tsx": {
      "flow": "Send event feedback (anonymous, signed-in or certificate)",
      "states": {
        "open survey": [
          "features/inventory/PublicEventFeedbackPage.states.test.tsx > open anonymous survey: required answer blocks the send, then a send shows the thank-you"
        ],
        "closed / bad link": [
          "features/inventory/PublicEventFeedbackPage.states.test.tsx > closed, not ended or bad link (400): says feedback is unavailable"
        ],
        "sign-in required": [
          "features/inventory/PublicEventFeedbackPage.states.test.tsx > sign-in survey for a signed-out visitor: offers member sign in and keeps Submit disabled"
        ],
        "certificate": [
          "features/inventory/PublicEventFeedbackPage.states.test.tsx > certificate survey: also sends the registration email"
        ],
        "refused": [
          "features/inventory/PublicEventFeedbackPage.states.test.tsx > a refused send keeps the answers and shows the reason"
        ]
      }
    },
    "features/inventory/PublicEventDetailPage.tsx": {
      "flow": "Event detail page: register, renew consent, download the calendar",
      "states": {
        "open event": [
          "features/inventory/PublicEventDetailPage.test.tsx > renders share metadata and sends invite, ticket and promo in registration"
        ],
        "missing contact fields": [
          "features/inventory/PublicEventDetailPage.test.tsx > requests missing contact fields and retries the same account registration"
        ],
        "no tickets": [
          "features/inventory/PublicEventDetailPage.test.tsx > blocks registration when only unavailable member tickets exist"
        ],
        "calendar download": [
          "features/inventory/PublicEventDetailPage.test.tsx > downloads calendar using configured tenant API transport"
        ],
        "closed, consent renewal": [
          "features/inventory/PublicEventDetailPage.consent-repair.test.tsx > renews a %s registration from the closed detail page",
          "features/inventory/PublicEventDetailPage.consent-repair.test.tsx > keeps signup closed with %s"
        ],
        "missing event": [
          "features/inventory/PublicEventDetailPage.test.tsx > shows an enumeration-safe missing event"
        ]
      }
    },
    "features/inventory/EventRegistrationForm.tsx": {
      "flow": "Register for an event (answers, waiver, sign-in in place)",
      "states": {
        "free / paid": [
          "features/inventory/EventRegistrationForm.payments.test.tsx > points a registered member at their Payments for the fee",
          "features/inventory/EventRegistrationForm.payments.test.tsx > says nothing about payment for a free event"
        ],
        "signed out": [
          "features/inventory/EventRegistrationForm.signIn.test.tsx > offers sign-in in place, keeps the answers, then registers"
        ],
        "full (409)": [
          "features/inventory/EventRegistrationForm.signIn.test.tsx > explains a full event (409) without offering sign-in"
        ],
        "members-only walk-in refusal": [
          "features/inventory/__conditions__/EventRegistrationForm.conditions.test.tsx > explains the members-only refusal for a walk-in claim session"
        ],
        "waiver": [
          "features/inventory/EventRegistrationForm.waiver.test.tsx > requires explicit consent and submits the exact current waiver tuple",
          "features/inventory/EventRegistrationForm.waiver.test.tsx > clears earlier consent when a live eligibility refresh changes the waiver"
        ],
        "registered / pending": [
          "features/inventory/EventRegistrationForm.ticketLink.test.tsx > links a confirmed place to its ticket page",
          "features/inventory/EventRegistrationForm.ticketLink.test.tsx > points a pending application at its registration, not a ticket"
        ]
      }
    },
    "features/inventory/MachineIntakeForm.tsx": {
      "flow": "Submit a public machine service intake form",
      "states": {
        "intake unavailable": [
          "features/inventory/MachineIntakeForm.test.tsx > does not load or submit a service form when intake is unavailable",
          "features/inventory/MachineIntakeForm.test.tsx > does not render a generic job form for an absent schema"
        ],
        "submitted": [
          "features/inventory/MachineIntakeForm.test.tsx > sends versioned typed fields, with blank optional numbers omitted",
          "features/inventory/MachineIntakeForm.test.tsx > links the returned tracking token to the tenant-aware status page"
        ]
      }
    },
    "features/inventory/PublicToolScanPanel.tsx": {
      "flow": "Scan a tool QR to check it out or return it, with a photo",
      "states": {
        "borrow": [
          "features/inventory/PublicToolScanPanel.test.tsx > keeps an uploaded photo across a mode switch and checks out after a scan",
          "features/inventory/PublicToolScanPanel.kit.test.tsx > clears the spent scan after a checkout, so the same tool is not checked out twice"
        ],
        "return": [
          "features/inventory/PublicToolScanPanel.test.tsx > shows one action at a time instead of side-by-side check out and return forms",
          "features/inventory/PublicToolScanPanel.kit.test.tsx > does not carry a checkout refusal or result into Return mode"
        ],
        "kit": [
          "features/inventory/PublicToolScanPanel.kit.test.tsx > asks for the kit counts and sends them with the checkout"
        ],
        "account-less off": [
          "features/inventory/PublicToolScanPanel.test.tsx > offers only Return when account-less checkout is switched off, because returns always stay open"
        ],
        "finished": [
          "features/inventory/PublicToolScanPanel.test.tsx > names a finished checkout in words rather than a raw status"
        ]
      }
    },
    "features/inventory/PublicSelfCheckoutPage.tsx": {
      "flow": "Public self-checkout page: sign in, then borrow or return a scanned tool",
      "states": {
        "signed out": [
          "features/inventory/PublicSelfCheckoutPage.test.tsx > asks a signed-out visitor to sign in before any photo, where member accounts are on"
        ],
        "signed in": [
          "features/inventory/PublicSelfCheckoutPage.test.tsx > opens the borrow step for a restored session"
        ],
        "account-less off": [
          "features/inventory/PublicSelfCheckoutPage.test.tsx > offers returns only on the contact path while account-less checkout is off"
        ],
        "account-less on": [
          "features/inventory/PublicSelfCheckoutPage.test.tsx > lets an account-less visitor borrow once the switch is on"
        ],
        "kit refused": [
          "features/inventory/PublicSelfCheckoutPage.kitError.test.tsx > offers a new scan after the kit preview refuses the QR"
        ]
      }
    },
    "features/inventory/PublicRequestPanel.tsx": {
      "flow": "Submit a borrow request from the public cart",
      "states": {
        "signed out": [
          "features/inventory/PublicRequestPanel.journey.test.tsx > gives a signed-out visitor a way to sign in instead of a silently disabled form"
        ],
        "account-only / membership rule": [
          "features/inventory/PublicRequestPanel.journey.test.tsx > does not tell an account-only borrower they need a membership",
          "features/inventory/PublicRequestPanel.journey.test.tsx > keeps the membership rule where the membership module is on"
        ],
        "account-less path": [
          "features/inventory/PublicRequestPanel.journey.test.tsx > asks no one to sign in on the account-less contact path",
          "features/inventory/PublicRequestPanel.journey.test.tsx > lets account-less checkout through when its switch is on"
        ],
        "submitted / owner change": [
          "features/inventory/PublicRequestPanel.owner.test.tsx > releases the ordinary fence after success and clears the original cart",
          "features/inventory/PublicRequestPanel.owner.test.tsx > does not clear a different owner's cart when the first owner completes late"
        ],
        "uncertain outcome": [
          "features/inventory/PublicRequestPanel.owner.test.tsx > retains an unknown ordinary outcome across remount until owned history is available and reviewed"
        ],
        "refused": [
          "features/inventory/PublicRequestPanel.owner.test.tsx > releases the ordinary fence on a definitive initial validation rejection"
        ]
      }
    },
    "features/inventory/useContactRequest.ts": {
      "flow": "Account-less contact details and the email code",
      "states": {
        "switched off": [
          "features/inventory/useContactRequest.states.test.tsx > account-less checkout off: no contact form and the request is always ready"
        ],
        "incomplete / ready": [
          "features/inventory/useContactRequest.states.test.tsx > on: not ready until name, email, phone and a 6-digit code are all given"
        ],
        "code sent": [
          "features/inventory/useContactRequest.states.test.tsx > sends the email code to the trimmed address and says it was sent"
        ],
        "code refused": [
          "features/inventory/useContactRequest.states.test.tsx > a refused code request exposes the reason, and editing the email clears it"
        ]
      }
    },
    "features/inventory/WaitlistJoin.tsx": {
      "flow": "Join or leave an out-of-stock item's waitlist",
      "states": {
        "out of stock": [
          "features/inventory/WaitlistJoin.test.tsx > shows Back around <date> only for an item that is out"
        ],
        "joined": [
          "features/inventory/WaitlistJoin.test.tsx > joins the waitlist for a signed-in member and says where they are in line"
        ],
        "refused": [
          "features/inventory/WaitlistJoin.test.tsx > shows the server's 'request it instead' refusal"
        ],
        "signed out / off / available": [
          "features/inventory/WaitlistJoin.test.tsx > stays hidden when signed out, switched off or the item is available"
        ]
      }
    },
    "features/inventory/NotifyWhenBack.tsx": {
      "flow": "Subscribe to or cancel a back-in-stock notification",
      "states": {
        "subscribe / cancel": [
          "features/inventory/NotifyWhenBack.test.tsx > subscribes the signed-in account with no contact input and cancels"
        ],
        "refused": [
          "features/inventory/NotifyWhenBack.test.tsx > reports an eligibility failure without showing a successful subscription"
        ],
        "every transport outcome": [
          "features/inventory/NotifyWhenBack_cx9_wp1r3c.test.tsx > covers every real watch transport method and no destination input"
        ]
      }
    },
    "features/staff/EquipmentSubjectReport.tsx": {
      "flow": "Download an event or booking equipment, loan-timeline or consumables report as CSV",
      "states": {
        "open preview": [
          "features/staff/EquipmentSubjectReport.test.tsx > opens and exports only the exact %s subject",
          "features/staff/EquipmentSubjectReport.timeline.test.tsx > opens and exports the exact %s loan timeline",
          "features/staff/EquipmentSubjectReport.consumables.test.tsx > loads the %s consumables summary without the loan workflow"
        ],
        "preview refused": [
          "features/staff/EquipmentSubjectReport.states.test.tsx > a refused preview says the report is unavailable for this access and offers no download"
        ],
        "download ok": [
          "features/staff/EquipmentSubjectReport.states.test.tsx > a loaded report downloads as a CSV file named for the subject and report"
        ],
        "download failed": [
          "features/staff/EquipmentSubjectReport.test.tsx > opens and exports only the exact %s subject"
        ],
        "collapsed": [
          "features/staff/EquipmentSubjectReport.states.test.tsx > Hide collapses an open report"
        ],
        "role / module gates": [
          "features/staff/EquipmentSubjectReport.test.tsx > hides %s reports without tenant, actions or either source",
          "features/staff/EquipmentSubjectReport.consumables.test.tsx > hides the %s consumables summary without its switch, module or actions"
        ]
      }
    },
    "features/staff/WarrantySection.tsx": {
      "flow": "Edit a warranty record and its documents",
      "states": {
        "no record yet": [
          "features/staff/WarrantySection.test.tsx > a host with no warranty yet offers Save immediately and says documents need a saved record"
        ],
        "record, unchanged / changed": [
          "features/staff/WarrantySection.test.tsx > shows save and discard once changed; save sends trimmed values and null for blank dates",
          "features/staff/WarrantySection.test.tsx > discard restores the saved values"
        ],
        "expiring / expired": [
          "features/staff/WarrantySection.test.tsx > shows the badge for expiring and expired warranties"
        ],
        "role: read-only": [
          "features/staff/WarrantySection.test.tsx > read-only mode disables fields and hides save, remove and upload"
        ],
        "document removal": [
          "features/staff/WarrantySection.test.tsx > removes a document only after confirmation, by id",
          "features/staff/WarrantySection.test.tsx > cancelling the removal sends nothing"
        ],
        "refused": [
          "features/staff/WarrantySection.test.tsx > shows the save error and keeps the edits",
          "features/staff/WarrantySection.test.tsx > shows a removal failure"
        ],
        "upload in flight": [
          "features/staff/WarrantySection.test.tsx > shows Uploading… while pending and the upload failure afterwards"
        ]
      }
    },
    "features/staff/panels/AssetEditForm.tsx": {
      "flow": "Edit a unit's tag, serial, container, notes and self-checkout flag",
      "states": {
        "available": [
          "features/staff/panels/inventoryEdit.states.test.tsx > an available unit saves trimmed values and reports saved",
          "features/staff/panels/inventoryEdit.states.test.tsx > Cancel leaves without sending anything"
        ],
        "issued / reserved (locked)": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a %s unit cannot be edited and says to finish the loan"
        ],
        "blank tag": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a blank asset tag cannot be saved"
        ],
        "refused 400": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a refused tag is named on the Asset tag field and the typed value is kept"
        ]
      }
    },
    "features/staff/panels/BulkImport.tsx": {
      "flow": "Bulk import inventory rows",
      "states": {
        "preview with errors": [
          "features/staff/panels/BulkImport.test.tsx > lets a partially valid preview import, skipping the rows with errors",
          "features/staff/panels/BulkImport.test.tsx > blocks import until QR code conflicts in the file are fixed"
        ],
        "applied": [
          "features/staff/panels/BulkImport.test.tsx > imports exactly the reviewed JSON payload",
          "features/staff/panels/BulkImport.test.tsx > refreshes the inventory list and categories after an applied import (UX-B 1.0.0)"
        ],
        "refused": [
          "features/staff/panels/BulkImport.test.tsx > keeps the source draft available after an import fails",
          "features/staff/panels/BulkImport.test.tsx > shows the server's reason when an .xlsx cannot be read"
        ]
      }
    },
    "features/staff/panels/Categories.tsx": {
      "flow": "Add, rename, reorder and delete catalogue categories",
      "states": {
        "empty": [
          "features/staff/panels/inventoryEdit.states.test.tsx > empty list offers Add category"
        ],
        "add": [
          "features/staff/panels/inventoryEdit.states.test.tsx > adds a category without a slug and refreshes the catalogue and public list"
        ],
        "edit": [
          "features/staff/panels/inventoryEdit.states.test.tsx > edits a row in place: Save sends the new name and never the slug",
          "features/staff/panels/inventoryEdit.states.test.tsx > a blank edited name cannot be saved"
        ],
        "delete (detaches products)": [
          "features/staff/panels/inventoryEdit.states.test.tsx > delete names how many products it detaches and sends nothing until confirmed"
        ],
        "refused": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a refused edit shows the server's reason"
        ],
        "validation 400": [
          "features/staff/__conditions__/fieldErrors400.inventoryMembers.conditions.test.tsx > Categories puts a refused slug on the Add category Slug field"
        ]
      }
    },
    "features/staff/panels/ConsumablesPanel.tsx": {
      "flow": "Log a take-and-go use of a consumable",
      "states": {
        "in stock": [
          "features/staff/panels/ConsumablesPanel.test.tsx > logs a take-and-go use with quantity and note"
        ],
        "use in flight / uncertain": [
          "features/staff/panels/ConsumablesPanel.shared-use.test.tsx > prevents the other use while a %s request is pending",
          "features/staff/panels/ConsumablesPanel.shared-use.test.tsx > keeps an uncertain ordinary use fenced across panel remount and directs the user to a manager"
        ],
        "refused (400) / failed (500)": [
          "features/staff/panels/ConsumablesPanel.shared-use.test.tsx > releases the ordinary fence after a first definitive 400",
          "features/staff/panels/ConsumablesPanel.shared-use.test.tsx > keeps both paths fenced after a post-effect 500 through panel remount"
        ],
        "role: cannot edit inventory": [
          "features/staff/panels/ConsumablesPanel.test.tsx > hides Log use from staff who cannot edit inventory"
        ]
      }
    },
    "features/staff/panels/ContainerCreateModal.tsx": {
      "flow": "Create a container and its QR label",
      "states": {
        "blank label": [
          "features/staff/panels/inventoryEdit.states.test.tsx > blank label: Create container is disabled"
        ],
        "created": [
          "features/staff/panels/inventoryEdit.states.test.tsx > creates with trimmed values, refreshes container and QR views and hands back the container"
        ],
        "refused (general)": [
          "features/staff/panels/inventoryEdit.states.test.tsx > an unexpected failure shows in the alert and keeps the dialog open"
        ],
        "validation 400": [
          "features/staff/__conditions__/fieldErrors400.inventoryMembers.conditions.test.tsx > ContainerCreateModal puts a refused label on the Label field"
        ]
      }
    },
    "features/staff/panels/ContainerDetail.tsx": {
      "flow": "Edit a container (label, move, kit components, warranty)",
      "states": {
        "active": [
          "features/staff/panels/ContainerDetail.test.tsx > shows no save bar until something changes, then saves the trimmed values and discards on request",
          "features/staff/panels/ContainerDetail.test.tsx > cannot save a blank label"
        ],
        "inactive": [
          "features/staff/panels/ContainerDetail.test.tsx > marks an inactive container as Inactive"
        ],
        "kit module on / off": [
          "features/staff/panels/ContainerDetail.test.tsx > includes kit components only when the kit module is on, and a kit change alone makes the form dirty"
        ],
        "role: no edit rights": [
          "features/staff/panels/ContainerDetail.test.tsx > toggles warranty through the actions menu, read-only without edit rights"
        ],
        "refused": [
          "features/staff/panels/ContainerDetail.test.tsx > shows the server error when the move fails and keeps the edits"
        ]
      }
    },
    "features/staff/panels/InventoryPanelParts.tsx": {
      "flow": "Unit actions (fix shelf, repair) in an item's unit list",
      "states": {
        "many units": [
          "features/staff/panels/IndividualAssets.pager.test.tsx > pages a unit list longer than 24 so units 25+ can be seen and edited (UX-B 1.0.0)"
        ],
        "role: viewer": [
          "features/staff/panels/IndividualAssets.pager.test.tsx > hides unit actions from a role that cannot edit inventory (decision 1092)"
        ],
        "refused (409 unit_reserved)": [
          "features/staff/panels/inventoryRefusals.test.ts > 409 %s"
        ]
      }
    },
    "features/staff/panels/InventoryWorkspace.tsx": {
      "flow": "Create and edit an item (fields, public availability)",
      "states": {
        "existing item": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > never sends tracking_mode in an item PATCH (the refused or unit-less path)",
          "features/staff/panels/InventoryConversion.matrix.test.tsx > offers no editable mode select on an existing item, only the explicit conversion"
        ],
        "new item": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > keeps the mode select when creating an item",
          "features/staff/panels/InventoryConversion.matrix.test.tsx > the create form asks individual items for units to create, keeping available equal to total"
        ],
        "individual item": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > an individual item offers no count adjustment and says its stock follows its units"
        ],
        "public / exact count": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > disables Show count unless the item is public and set to Exact count",
          "features/staff/panels/InventoryConversion.matrix.test.tsx > warns that Exact count without Show count shows members a status only"
        ],
        "validation 400": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > places a 400 on the field it belongs to"
        ],
        "role: viewer": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > a viewer without edit_inventory sees read-only fields and no dead controls",
          "features/staff/panels/InventoryConversion.matrix.test.tsx > the inventory list offers Add item only to an editor (edit=%s)"
        ],
        "role: editor": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > an editor sees conversion, archive and quantity adjustment"
        ]
      }
    },
    "features/staff/panels/MarkBoughtDialog.tsx": {
      "flow": "Record a to-buy item as bought (amount, method, supplier)",
      "states": {
        "hardware item": [
          "features/staff/panels/MarkBoughtDialog.test.tsx > records the amount, method and free-text supplier, leaving currency to the server"
        ],
        "from a machine consumable": [
          "features/staff/panels/MarkBoughtDialog.test.tsx > asks for grams received when the row came from a machine consumable"
        ],
        "vendor picker on": [
          "features/staff/panels/MarkBoughtDialog.test.tsx > sends the saved vendor id when the vendor picker is on"
        ],
        "refused (409 ledger codes, 403)": [
          "features/staff/panels/MarkBoughtDialog.test.tsx > explains 409 ledger codes and a 403 in plain words"
        ]
      }
    },
    "features/staff/panels/ProcurementMoveModal.tsx": {
      "flow": "Move a received to-buy item into inventory or printing",
      "states": {
        "hardware item": [
          "features/staff/panels/procurementScanner.states.test.tsx > hardware: moves a received item into inventory, refreshes inventory and the to-buy list, then closes",
          "features/staff/panels/procurementScanner.states.test.tsx > hardware: a blank name cannot be moved"
        ],
        "printing item": [
          "features/staff/panels/procurementScanner.states.test.tsx > printing: moves to the printing destination and never calls the inventory route"
        ],
        "refused": [
          "features/staff/panels/procurementScanner.states.test.tsx > a refused move keeps the dialog open and shows the server's reason"
        ]
      }
    },
    "features/staff/panels/ProcurementPanel.tsx": {
      "flow": "Move a to-buy item through requested -> approved -> ordered -> received -> moved to inventory",
      "states": {
        "requested / approved": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > requested approves and approved marks ordered, saving the full draft with the new status",
          "features/staff/panels/ProcurementPanelRows.test.tsx > Cancel request asks first, then saves the cancelled status"
        ],
        "ordered": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > ordered opens the drawer pre-set to Received instead of saving blind, with the receipt hint"
        ],
        "received, not moved": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > received and cancelled rows have no next step; a received unmoved row offers the move",
          "features/staff/panels/ProcurementPanelRows.test.tsx > keeps the status editable before the stock is moved to inventory"
        ],
        "received, moved to inventory": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > a received row already moved offers neither",
          "features/staff/panels/ProcurementPanelRows.test.tsx > locks the status and the delete once the stock is in inventory, and says why"
        ],
        "cancelled": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > omits Mark bought without the handler or a next step, and Cancel once received or cancelled"
        ],
        "delete": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > Delete confirms before calling onDelete",
          "features/staff/panels/ProcurementPanelRows.test.tsx > cancelling the delete dialog closes it without deleting"
        ],
        "refused": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > shows the update error inside the open drawer, and the delete error beside the row"
        ],
        "conflict: moved to inventory (409 purchase_moved_to_inventory)": [
          "features/staff/panels/ProcurementPanel.refusals.test.tsx > says a purchase already in inventory can't change status, and points to Inventory"
        ],
        "conflict: received, delete (409 purchase_received_cannot_delete)": [
          "features/staff/panels/ProcurementPanel.refusals.test.tsx > says a received purchase can't be deleted, inside the delete confirmation"
        ],
        "double submit": [
          "features/staff/panels/ProcurementPanelRows.test.tsx > shows Saving… and disables the button while an update is pending"
        ]
      }
    },
    "features/staff/panels/ProcurementReceipts.tsx": {
      "flow": "Attach, open and delete purchase receipts",
      "states": {
        "no receipts": [
          "features/staff/panels/procurementScanner.states.test.tsx > no receipts: says so"
        ],
        "upload": [
          "features/staff/panels/procurementScanner.states.test.tsx > uploads a file through the presign, the storage PUT and the receipt record, then refreshes"
        ],
        "upload refused": [
          "features/staff/panels/procurementScanner.states.test.tsx > a failed storage upload shows the status and records no receipt"
        ],
        "delete": [
          "features/staff/panels/procurementScanner.states.test.tsx > delete asks first, then removes the receipt by id"
        ],
        "delete refused": [
          "features/staff/panels/procurementScanner.states.test.tsx > a refused delete shows the reason"
        ]
      }
    },
    "features/staff/panels/QrLabelPrinterSend.tsx": {
      "flow": "Send a QR label batch to the label printer",
      "states": {
        "printer enrolled": [
          "features/staff/panels/RefillAndLabelPrinter.test.tsx > sends the batch to the active label printer and shows the history"
        ],
        "no printer": [
          "features/staff/panels/RefillAndLabelPrinter.test.tsx > explains when no label printer is enrolled"
        ]
      }
    },
    "features/staff/panels/RefillConsumableDialog.tsx": {
      "flow": "Refill a machine consumable from a received purchase",
      "states": {
        "received, from a consumable": [
          "features/staff/panels/RefillAndLabelPrinter.test.tsx > credits the grams received back to the source consumable"
        ],
        "other states": {
          "na": "Offered only on a received row that came from a consumable and is not yet moved (ProcurementPanelRows 'a received row that came from a consumable says Refill consumable')."
        }
      }
    },
    "features/staff/panels/ReorderSuggestions.tsx": {
      "flow": "Draft a purchase order from a low-stock suggestion",
      "states": {
        "item at reorder point": [
          "features/staff/panels/ReorderSuggestions.test.tsx > creates a draft for the selected product in the selected makerspace"
        ],
        "nothing low": [
          "features/staff/panels/inventoryEdit.states.test.tsx > nothing at its reorder point shows no callout"
        ],
        "role: cannot procure": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a viewer who cannot procure sees the suggestions without a draft button"
        ],
        "no reorder quantity": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a product with no reorder quantity cannot be drafted"
        ],
        "refused": [
          "features/staff/panels/inventoryEdit.states.test.tsx > a refused draft shows the reason and no success message"
        ]
      }
    },
    "features/staff/panels/ScannerUnknownCode.tsx": {
      "flow": "Register an unrecognised QR code by creating or linking an item",
      "states": {
        "role: cannot create": [
          "features/staff/panels/procurementScanner.states.test.tsx > cannot create: only linking to an existing item is offered"
        ],
        "create item": [
          "features/staff/panels/procurementScanner.states.test.tsx > create: registers a quantity item with the scanned code"
        ],
        "link existing": [
          "features/staff/panels/procurementScanner.states.test.tsx > link to a counted item: asks for confirmation before sending"
        ],
        "conflict (409): already linked": [
          "features/staff/panels/procurementScanner.states.test.tsx > conflict (409): shows which item already owns the code and never replaces it"
        ],
        "refused": [
          "features/staff/panels/procurementScanner.states.test.tsx > other failure: shows the server's reason in an alert"
        ]
      }
    },
    "features/staff/panels/StocktakeCountSection.tsx": {
      "flow": "Record count lines in a stocktake",
      "states": {
        "counting": [
          "features/staff/panels/StocktakeCountSection.test.tsx > resolves one scan at a time and announces the result; a failed scan is an alert (UX-B 1.0.0)",
          "features/staff/panels/StocktakeCountSection.test.tsx > shows stored asset condition for a normal count"
        ],
        "counting, blind": [
          "features/staff/panels/StocktakeCountSection.test.tsx > hides stored asset condition in a blind count selector"
        ],
        "completed / approved / applied": [
          "features/staff/panels/StocktakeCountSection.test.tsx > keeps completed sessions read-only"
        ]
      }
    },
    "features/staff/panels/StocktakeDiscipline.tsx": {
      "flow": "Set the count policy and schedule or pause recurring counts",
      "states": {
        "policy edit": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > policy changed: saves the blind default and refreshes the policy"
        ],
        "policy refused": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > a refused policy save shows the server's reason"
        ],
        "new schedule": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > schedules a count with its interval and first due date, then refreshes the schedules"
        ],
        "schedule refused": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > a refused schedule shows the reason"
        ],
        "active -> paused": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > an active schedule can be paused"
        ],
        "paused -> active": [
          "features/staff/panels/StocktakeDiscipline.states.test.tsx > a paused schedule offers Enable schedule"
        ]
      }
    },
    "features/staff/panels/StocktakeSessionPanel.tsx": {
      "flow": "Start, complete, approve and apply a stocktake",
      "states": {
        "none": [
          "features/staff/panels/StocktakePanel.states.test.tsx > shows the empty state with a Start count action when there are no sessions",
          "features/staff/panels/StocktakePanel.states.test.tsx > lets staff cancel the Start count dialog without creating a session"
        ],
        "counting": [
          "features/staff/panels/StocktakePanel.states.test.tsx > offers Continue on a counting session and never Approve or Apply to a plain staff member"
        ],
        "completed / approved": [
          "features/staff/panels/StocktakePanel.states.test.tsx > lets a superadmin approve a completed count and asks for confirmation before applying an approved one"
        ],
        "load failure": [
          "features/staff/panels/StocktakePanel.states.test.tsx > shows a retryable error when the session list fails to load"
        ]
      }
    },
    "features/staff/panels/TrackingConversionDialog.tsx": {
      "flow": "Convert an item between counted and per-unit tracking",
      "states": {
        "quantity, all on the shelf": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > shows units to create and that it cannot be undone before confirm, then converts once"
        ],
        "individual, all on the shelf": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > words the individual → count direction with the units retired and QR revoked"
        ],
        "reserved / issued / open flows (blocked)": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > names every blocker and offers no live confirm while something is out",
          "features/staff/panels/InventoryConversion.matrix.test.tsx > shows the blockers a 409 names when something changed after the preview"
        ],
        "conflict: already converted (409 already_target_mode)": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > a stale view (already_target_mode) shows the server's sentence and refreshes"
        ],
        "gate: asset units off": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > explains a switched-off Asset units area instead of a raw not-found"
        ],
        "role: no edit_inventory": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > explains a 403 on the check without a Retry and without a confirm"
        ],
        "server failure": [
          "features/staff/panels/InventoryConversion.matrix.test.tsx > offers Retry after a server failure and recovers"
        ]
      }
    },
    "features/staff/panels/VendorsPanel.tsx": {
      "flow": "Add and archive vendors",
      "states": {
        "new": [
          "features/staff/panels/VendorsPanel.test.tsx > adds a vendor"
        ],
        "live -> archived": [
          "features/staff/panels/VendorsPanel.test.tsx > archives a vendor after confirming, and reads archived ones on their tab"
        ],
        "validation 400": [
          "features/staff/__conditions__/fieldErrors400.inventoryMembers.conditions.test.tsx > VendorsPanel puts a refused email on the vendor's Email field"
        ]
      }
    },
    "features/staff/panels/useInventoryArchive.ts": {
      "flow": "Archive an item, with undo",
      "states": {
        "active": [
          "features/staff/panels/useInventoryArchive.test.tsx > undoes a successful archive through the real unarchive endpoint and refreshes server state"
        ],
        "archive in flight": [
          "features/staff/panels/useInventoryArchive.test.tsx > blocks an overlapping archive while a reversal is still in flight"
        ],
        "newer change on the same item": [
          "features/staff/panels/useInventoryArchive.test.tsx > retires an older undo when a newer change touches the same item"
        ],
        "signed out mid-flight": [
          "features/staff/panels/useInventoryArchive.test.tsx > does not expose a late archive result to a new authentication session"
        ]
      }
    },
    "features/staff/panels/useQrBatchBuilder.ts": {
      "flow": "Build and print QR label batches",
      "states": {
        "every action x outcome": [
          "features/staff/panels/useQrBatchBuilder_cx9_wp1r3c.test.tsx > has a state and transport case for every mutation declared by the real hook",
          "features/staff/panels/useQrBatchBuilder_cx9_wp1r3c.test.tsx > ${operation}: pending, ${outcome}, exact requests and cache refresh"
        ]
      }
    },
    "features/staff/panels/useStaffScanner.ts": {
      "flow": "Scanner actions on a resolved QR (revoke, rebind, move asset)",
      "states": {
        "every action x outcome": [
          "features/staff/panels/useStaffScanner_cx9_wp1r3c.test.tsx > censuses all mutations in the actual scanner hook",
          "features/staff/panels/useStaffScanner_cx9_wp1r3c.test.tsx > ${operation}: exact request, pending state, ${outcome} and refresh"
        ],
        "rebind": [
          "features/staff/panels/useStaffScanner.rebind.test.tsx > never pre-selects a rebind target, so Save cannot point a label at whatever product sorted first (UX-B 1.0.0)"
        ]
      }
    },
    "features/staff/panels/useStockTransfer.ts": {
      "flow": "Move stock between containers or makerspaces",
      "states": {
        "role: read-only": [
          "features/staff/panels/procurementScanner.states.test.tsx > role: read-only: no New transfer and a read-only note"
        ],
        "invalid line": [
          "features/staff/panels/procurementScanner.states.test.tsx > a line with no product is refused locally and nothing is sent",
          "features/staff/panels/StockTransferPanel.test.tsx > keeps transfer inputs and reason validation in the two-step dialog"
        ],
        "valid transfer": [
          "features/staff/panels/procurementScanner.states.test.tsx > a valid transfer sends the trimmed reason and lines, refreshes transfers and closes the dialog"
        ],
        "refused": [
          "features/staff/panels/procurementScanner.states.test.tsx > a refused transfer keeps the dialog and the typed reason"
        ]
      }
    },
    "features/staff/shelf/ShelfChecksPanel.tsx": {
      "flow": "Walk shelves, mark each OK or Needs attention and save the check",
      "states": {
        "marks saved": [
          "features/staff/shelf/shelf.test.tsx > marks locations and saves one shelf check with notes",
          "features/staff/shelf/shelf.states.test.tsx > a saved walk clears the marks and says so"
        ],
        "no marks": [
          "features/staff/shelf/shelf.states.test.tsx > no marks yet: Save is disabled and no check is sent"
        ],
        "save refused": [
          "features/staff/shelf/shelf.states.test.tsx > a refused save keeps the marks so the walk is not lost"
        ],
        "no locations": [
          "features/staff/shelf/shelf.states.test.tsx > no storage locations match: explains instead of offering a save"
        ]
      }
    },
    "features/staff/shelf/ShowOnShelf.tsx": {
      "flow": "Point the shelf pointer at an item, box or location, or clear it",
      "states": {
        "covered": [
          "features/staff/shelf/shelf.test.tsx > points and clears when covered, sending only the target",
          "features/staff/shelf/shelf.states.test.tsx > list that already knows coverage makes no coverage request"
        ],
        "not covered / switched off": [
          "features/staff/shelf/shelf.test.tsx > shows nothing when no pointer covers the target",
          "features/staff/shelf/shelf.test.tsx > shows nothing when the integrations switch is off (404)"
        ],
        "refused": [
          "features/staff/shelf/shelf.states.test.tsx > covered target: a refused pointer shows an alert and the buttons stay usable"
        ]
      }
    },
    "features/staff/shelf/StocktakeShelfGuide.tsx": {
      "flow": "Guide a stocktake shelf by shelf with the pointer",
      "states": {
        "first uncounted shelf": [
          "features/staff/shelf/shelf.test.tsx > points at the first uncounted shelf"
        ],
        "no saved position": [
          "features/staff/shelf/shelf.test.tsx > moves on to the next shelf once the first is counted and flags a shelf with no saved position"
        ],
        "no pointer in the space": [
          "features/staff/shelf/shelf.test.tsx > stays out of the way when the space has no pointer"
        ],
        "skip a shelf": [
          "features/staff/shelf/shelf.states.test.tsx > skipping a shelf moves to the next one without pointing at the skipped shelf again"
        ],
        "all counted / finish": [
          "features/staff/shelf/shelf.states.test.tsx > every shelf counted: says so, and Finish clears the pointer"
        ],
        "refused": [
          "features/staff/shelf/shelf.states.test.tsx > a refused pointer shows an alert while guiding"
        ]
      }
    },
  },
};
