import type { AreaRegistry } from "./types";

/** UI-EDIT-A edit flows for machines (decisions 1121-1123). */
export const registry: AreaRegistry = {
  area: "machines",
  owner: "UI-EDIT-A",
  owns: [
    "features/staff/panels/machine/",
    "features/staff/panels/MachineTypesPanel.tsx",
    "features/staff/panels/MachinePublicSettings.tsx",
    "features/staff/panels/DeviceIdentitySection.tsx",
    "features/staff/repairs/",
    "features/machine-access/",
    "features/machine-event-use/StaffEventLink.tsx",
    "features/incidents/",
    "features/safety/",
    "features/supervised-sessions/",
    "features/machine-jobs/JobChangesPanel.tsx",
    "features/machine-jobs/JobConsumablesReportCard.tsx",
    "features/machine-jobs/JobQuoteCard.tsx",
    "features/machine-jobs/MemberJobWatch.tsx",
    "features/machine-jobs/useJobRequest.ts",
    "features/machine-sessions/UseMachinePage.tsx",
  ],
  pendingCeiling: 0,
  flows: {
    "features/staff/panels/machine/adapters/useSaveTypeProfile.ts": {
      "flow": "Set safety defaults per machine type",
      "states": {
        "saved": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > edits a machine type's safety defaults"
        ],
        "no machine types": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > says there are no machine types yet"
        ],
        "out of range": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > rejects a minutes value out of range and sends nothing"
        ],
        "refused": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > shows a refused save in the form"
        ],
        "no device adapters": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > shows the template safety values as notes when device adapters are unavailable"
        ],
        "adapters available: template start / bad number / refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > starts the safety form from the template when nothing is saved, refuses a bad number and shows a refused save"
        ]
      }
    },
    "features/staff/panels/machine/adapters/useSaveBindingConfig.ts": {
      "flow": "Save a target's safety settings and laser caps",
      "states": {
        "follows the type / overrides": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > starts a value on the machine type's setting and sends nothing for a key left inheriting, keeping the pointer caps",
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > shows which safety values follow the type and which are overridden, and saves only the overrides"
        ],
        "out of range": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > rejects a value outside 1 to 1440 and does not send it"
        ],
        "refused / revoked adapter": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > shows a refused save in the form and disables saving on a revoked adapter"
        ],
        "out of range / refused / keeps other overrides": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > rejects out-of-range laser limits, keeps the other overrides when saving and shows a refusal"
        ]
      }
    },
    "features/staff/panels/machine/ServiceQueueDialog.tsx": {
      flow: "Fail or cancel a service job from the queue",
      states: {
        "cancel with material used": ["features/staff/panels/machine/ServiceConsoleCancel.test.tsx > pre-fills the material used so far and sends the confirmed amount"],
        "fail with fault": ["features/staff/panels/machine/MachineServiceConsole.test.tsx > fails a job with what went wrong and whose fault, so a space fault re-queues it (decision 2138)"],
      },
    },
    "features/incidents/api.ts": {
      "flow": "Record, triage and follow up incidents (staff) and report one (member)",
      "states": {
        "staff records an incident": [
          "features/incidents/api.states.test.tsx > records a staff incident and refreshes the whole register"
        ],
        "triage and follow-up actions": [
          "features/incidents/api.states.test.tsx > triages with a patch, caches the incident, then adds and ticks off follow-up actions"
        ],
        "member report": [
          "features/incidents/api.states.test.tsx > lets a member report on the member route and refreshes only that member's reports"
        ],
        "refused: register off / missing / forbidden / rate limited": [
          "features/incidents/api.states.test.tsx > says the register is off, a record is missing, the member may not change it, or they are reporting too fast",
          "features/incidents/api.states.test.tsx > surfaces a refused triage and keeps the cached incident"
        ]
      }
    },
    "features/machine-access/MachineAccessGrantForm.tsx": {
      "flow": "Grant one member access to a machine or type",
      "states": {
        "single machine": [
          "features/machine-access/MachineAccessControls.test.tsx > targets a single machine when one is chosen and calls onDone on full success"
        ],
        "end date (local day)": [
          "features/machine-access/accessEnd.test.ts > ends access at the end of the chosen local day, never at UTC midnight before it (UX-B 1.0.0)"
        ]
      }
    },
    "features/machine-access/MachineAccessPanel.tsx": {
      "flow": "Revoke a member's machine access grant",
      "states": {
        "live": [
          "features/machine-access/MachineAccessPanel.states.test.tsx > a live grant warns the member loses access now",
          "features/machine-access/MachineAccessPanel.test.tsx > revokes after confirmation and refreshes the list"
        ],
        "expired": [
          "features/machine-access/MachineAccessPanel.states.test.tsx > an expired grant says it already ended and revoking only records the withdrawal"
        ],
        "revoked": [
          "features/machine-access/MachineAccessPanel.states.test.tsx > a revoked grant offers no revoke at all"
        ],
        "refused": [
          "features/machine-access/MachineAccessPanel.states.test.tsx > shows a refused revoke once, inside the dialog"
        ]
      }
    },
    "features/machine-access/MachineRequiredQuiz.tsx": {
      flow: "Set the required test for a machine",
      states: { "scoped save": ["features/machine-access/MachineRequiredQuiz.test.tsx > saves a scoped test requirement and displays the setting returned by the API"] },
    },
    "features/staff/panels/machine/PublicPrinterQueueSetup.tsx": {
      flow: "Change public print intake for the selected space",
      states: { "intake opened": ["features/staff/panels/MachinesPanel.test.tsx > enables public print intake for the selected space and refreshes both public lists"] },
    },
    "features/machine-access/OpenToAllToggle.tsx": {
      "flow": "Open a machine (type) to every member, or close it",
      "states": {
        "open / closed": [
          "features/machine-access/MachineAccessControls.test.tsx > saves the switch and explains the consequence of each state"
        ],
        "role: no permission / refused": [
          "features/machine-access/MachineAccessControls.test.tsx > is read-only without permission and shows a failed save"
        ]
      }
    },
    "features/machine-access/RegisterMachineAccessBar.tsx": {
      "flow": "Grant machine access to several selected members",
      "states": {
        "nobody selected": [
          "features/machine-access/MachineAccessControls.test.tsx > shows nothing until someone is selected"
        ],
        "members selected": [
          "features/machine-access/MachineAccessControls.test.tsx > grants the selected memberships access to a type and finishes"
        ],
        "partly refused": [
          "features/machine-access/MachineAccessControls.test.tsx > stays open and counts the failures",
          "features/machine-access/MachineAccessControls.test.tsx > keeps only the members who failed, so staff can retry them"
        ]
      }
    },
    "features/machine-event-use/StaffEventLink.tsx": {
      "flow": "Link a machine session, job or booking to an event",
      "states": {
        "session": [
          "features/machine-event-use/StaffEventLink.lists.test.tsx > shows the session on the event's machine-use section after it is logged there"
        ],
        "job": [
          "features/machine-event-use/StaffEventLink.lists.test.tsx > refreshes the job board and job lists for a job"
        ],
        "booking, refused": [
          "features/machine-event-use/StaffEventLink.lists.test.tsx > refreshes the bookings lists for a booking, and nothing when the save is refused"
        ]
      }
    },
    "features/safety/api.ts": {
      "flow": "Tag a machine out and release it (lockout / tag-out)",
      "states": {
        "in use (not tagged out)": [
          "features/safety/TagOutPanel.test.tsx > tags a machine out with a reason and shows earlier tag-outs"
        ],
        "tagged out, manager": [
          "features/safety/TagOutPanel.test.tsx > releases only with a sign-off note",
          "features/safety/tagOutLists.test.tsx > clears the lock-out from the picker after the release is signed off"
        ],
        "tagged out, operator without release authority": [
          "features/safety/TagOutPanel.test.tsx > tells an operator without release authority that a manager must sign off"
        ],
        "tagged out, seen elsewhere": [
          "features/safety/tagOutLists.test.tsx > marks the machine locked out in the supervised-session picker once tagged out",
          "features/safety/TagOutPanel.test.tsx > shows members the locked-out banner"
        ]
      }
    },
    "features/staff/panels/DeviceIdentitySection.tsx": {
      "flow": "Rename a device, set its offline threshold, rotate or reissue its enrollment, create or revoke it",
      "states": {
        "active device": [
          "features/staff/panels/DevicesPanel.test.tsx > shows status, shortened fingerprint and accessible controls",
          "features/staff/panels/DevicesPanel.test.tsx > loads the next page using a tenant query key and invalidates list/detail on save"
        ],
        "pending / revoked status": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > labels the enrollment button by device status and blocks revoking a device that is already revoked"
        ],
        "unsaved name change / failed change": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > shows save actions only once the name changes, and shows a failed change as a retry line"
        ],
        "enrollment issued": [
          "features/staff/panels/DevicesPanel.test.tsx > keeps enrollment out of query/mutation caches and storage, and Escape discards it",
          "features/staff/panels/machine/MachineDevices.states.test.tsx > hands the one-time enrollment to the caller without keeping it in the form"
        ],
        "revoke needs confirmation": [
          "features/staff/panels/DevicesPanel.test.tsx > requires confirmation before revocation"
        ],
        "create: new device / double click / refused": [
          "features/staff/panels/DevicesPanel.test.tsx > creates a device and consumes the one-time grant locally",
          "features/staff/panels/DevicesPanel.test.tsx > a double click creates one device and the footer shows Creating…",
          "features/staff/panels/DevicesPanel.test.tsx > shows the server's refusal instead of a generic retry line"
        ]
      }
    },
    "features/staff/panels/MachinePublicSettings.tsx": {
      "flow": "Show or hide a machine on the public page and preview what the public sees",
      "states": {
        "private -> public": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > shows what the public sees and publishes the machine when the box is ticked"
        ],
        "refused publish / preview failed": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > shows a refused publish and a failed preview as messages"
        ]
      }
    },
    "features/staff/panels/MachineTypesPanel.tsx": {
      "flow": "Create machine types and set their pricing",
      "states": {
        "new type": [
          "features/staff/panels/MachineTypesPanel.test.tsx > rejects blank and case-insensitive duplicate entries before creation",
          "features/staff/__conditions__/fieldErrors400.conditions.test.tsx > MachineTypesPanel puts a refused slug on the create form's Slug field"
        ],
        "role: read-only": [
          "features/staff/panels/MachineTypesPanel.test.tsx > keeps the booking disclosure visible to read-only staff"
        ],
        "pricing failed to load": [
          "features/staff/panels/MachineTypesPanel.test.tsx > never offers Save pricing while the stored rate card failed to load, so prices are not overwritten with 0.00"
        ]
      }
    },
    "features/staff/panels/machine/CertificationGrants.tsx": {
      "flow": "Grant, renew or revoke a member's certification on a machine type",
      "states": {
        "no grants / valid / expired / revoked": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > says no grants yet, and tells valid, expired and revoked grants apart"
        ],
        "revoke (confirmation, notes)": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > revokes only after a confirmation that warns the member loses it now, sending the notes"
        ],
        "grant to a member / inactive type": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > grants to a chosen member, and offers no grant or renew controls on an inactive type"
        ]
      }
    },
    "features/staff/panels/machine/CertificationsPanel.tsx": {
      "flow": "Renew a member's training record for a machine type",
      "states": {
        "granted": [
          "features/staff/panels/machine/CertificationsPanel.test.tsx > shows this type's training roster and renews through the audited endpoint"
        ],
        "load failure": [
          "features/staff/panels/machine/CertificationsPanel.test.tsx > shows a failed list as an error without claiming there are no types"
        ]
      }
    },
    "features/staff/panels/machine/ConsumablePoolCreateForm.tsx": {
      "flow": "Create a shared consumable pool (colours, quantity)",
      "states": {
        "new, printer type": [
          "features/staff/panels/machine/ConsumablePoolCreateForm.test.tsx > selects a named tile and submits its most recent pool hex separately",
          "features/staff/panels/machine/ConsumablePoolCreateForm.test.tsx > refuses a case-insensitive duplicate custom colour before sending"
        ],
        "new, generic type": [
          "features/staff/panels/machine/ConsumablePoolCreateForm.test.tsx > keeps generic machine types on free-text fields with an optional swatch picker"
        ],
        "role: no configure permission": [
          "features/staff/panels/machine/ConsumablePoolCreateForm.test.tsx > hides custom colour configuration without machine-type configure permission"
        ],
        "validation 400": [
          "features/staff/__conditions__/fieldErrors400.conditions.test.tsx > ConsumablePoolCreateForm puts a refused quantity on the Initial quantity field"
        ]
      }
    },
    "features/staff/panels/machine/ConsumablesTab.tsx": {
      "flow": "Link, unlink and log machine consumables",
      "states": {
        "count consumable linked": [
          "features/staff/panels/machine/ConsumablesTab.test.tsx > asks before unlinking and says the inventory stock does not change",
          "features/staff/panels/machine/ConsumablesTab.test.tsx > refreshes the space's consumables list after a logged use"
        ],
        "grams consumable linked": [
          "features/staff/panels/machine/ConsumablesTab.test.tsx > warns that a grams balance is deleted, and cancelling sends nothing"
        ],
        "refused": [
          "features/staff/panels/machine/ConsumablesTab.test.tsx > shows a refusal inside the dialog and keeps the consumable listed"
        ]
      }
    },
    "features/staff/panels/machine/DocumentsTab.tsx": {
      "flow": "Delete a machine document",
      "states": {
        "document attached": [
          "features/staff/panels/machine/DocumentsTab.test.tsx > asks before permanently deleting a machine document (UX-PRO K3)"
        ]
      }
    },
    "features/staff/panels/machine/ErrorsTab.tsx": {
      "flow": "Log an error against a machine",
      "states": {
        "empty / listed": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > lists logged errors with who logged them, and says none are logged when empty"
        ],
        "role: can operate / viewer": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > adds a log with the chosen severity, and hides the form from a viewer who cannot operate"
        ],
        "refused": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > shows a refused log under the form"
        ]
      }
    },
    "features/staff/panels/machine/HandoverCollectDialog.tsx": {
      "flow": "Hand a finished job to the member at the pickup desk",
      "states": {
        "ready to collect": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > searches requesters on the server, shows unpaid money, and hands over through the collect dialog (MC3)"
        ],
        "payment due": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > says the charge is due when pay-before-pickup refuses, and offers no cash button without authority"
        ],
        "wrong pickup code": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > says the pickup code does not match when the desk typed the wrong one, and keeps the dialog open"
        ]
      }
    },
    "features/staff/panels/machine/HandoverConsole.tsx": {
      "flow": "Hand a finished machine job to its requester",
      "states": {
        "ready, paid": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > searches requesters on the server, shows unpaid money, and hands over through the collect dialog (MC3)"
        ],
        "ready, payment due": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > says the charge is due when pay-before-pickup refuses, and offers no cash button without authority",
          "features/staff/panels/machine/HandoverConsole.test.tsx > lets a desk holding record_payment record the job's cash on the row"
        ],
        "uncollected 14+ days": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > offers Not collected only after 14 days and posts the uncollected action"
        ],
        "after the change": [
          "features/staff/panels/machine/HandoverConsole.test.tsx > refreshes the job board, the job lists and the Pickups count after a hand-over or Not collected (UX-B P2 stale lists)"
        ]
      }
    },
    "features/staff/panels/machine/MachineCreateForm.tsx": {
      "flow": "Create a machine (name, type, make/model, location; then photo and warranty)",
      "states": {
        "new": [
          "features/staff/panels/machine/MachineCreateForm.test.tsx > creates a built-in printer with its make/model payload and location"
        ],
        "created (extras)": [
          "features/staff/panels/machine/MachineCreateForm.test.tsx > shows photo and warranty extras only after the machine is created",
          "features/staff/panels/machine/MachineCreateForm.test.tsx > keeps creation success clear when optional warranty saving fails"
        ],
        "validation 400": [
          "features/staff/__conditions__/fieldErrors400.conditions.test.tsx > MachineCreateForm puts a refused name on the Name field"
        ]
      }
    },
    "features/staff/panels/machine/MachineReminderPolicy.tsx": {
      "flow": "Set a machine type's maintenance reminder lead and grace days",
      "states": {
        "blank (default) / zero (disabled) / value": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > sends a blank field as null so the default applies, and zero as zero"
        ],
        "hidden / refused": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > renders nothing while hidden and shows a refused save"
        ]
      }
    },
    "features/staff/panels/machine/MachineServiceConsole.tsx": {
      "flow": "Service console job actions (cancel, log usage, reject/fail) for a machine type",
      "states": {
        "queued / running": [
          "features/staff/panels/machine/ServiceConsoleCancel.test.tsx > shows the server ETA in the row and cancels through a confirmation, then refetches",
          "features/staff/panels/machine/ServiceConsoleCancel.test.tsx > pre-fills the material used so far and sends the confirmed amount"
        ],
        "destructive action": [
          "features/staff/panels/machine/ServiceConsoleResponsive.test.tsx > names a destructive action on a danger button instead of a green Confirm"
        ],
        "fixed type": [
          "features/staff/panels/machine/MachineServiceConsole.test.tsx > uses its fixed machine type without rendering a type selector"
        ]
      }
    },
    "features/staff/panels/machine/MaintenanceFeedControl.tsx": {
      "flow": "Create, rotate or revoke the private maintenance calendar link",
      "states": {
        "create or rotate / revoke": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > shows the private URL after creating or rotating, and clears it when the link is revoked"
        ],
        "refused": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > shows a refused request as a message and never reveals a URL"
        ]
      }
    },
    "features/staff/panels/machine/MaterialCataloguePanel.tsx": {
      "flow": "Add or disable materials and edit the job intake schema of a machine type",
      "states": {
        "materials on: add and toggle": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > adds a material with its split colours and toggles an existing one off"
        ],
        "materials switch off": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > offers no add form and reads no materials while the materials switch is off"
        ],
        "member questions: custom type with intake on": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > offers the member questions only for a custom type with intake on"
        ],
        "refused": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > shows a refused material"
        ]
      }
    },
    "features/staff/panels/machine/OperatorsTab.tsx": {
      "flow": "Add and remove machine operators",
      "states": {
        "operator assigned": [
          "features/staff/panels/machine/OperatorsTab.test.tsx > asks before removing an operator and names the access they lose",
          "features/staff/panels/machine/OperatorsTab.test.tsx > sends nothing when cancelled"
        ],
        "refused": [
          "features/staff/panels/machine/OperatorsTab.test.tsx > shows a refusal inside the dialog and keeps the operator listed"
        ]
      }
    },
    "features/staff/panels/machine/OverviewTab.tsx": {
      "flow": "Take a machine down (maintenance / offline) from its overview",
      "states": {
        "idle / running -> down": [
          "features/staff/panels/machine/OverviewTab.downtime.test.tsx > asks for a reason and expected-back time when taking a machine down"
        ],
        "active": [
          "features/staff/panels/machine/OverviewTab.lifecycle.test.tsx > an active machine's details, photo and status are editable"
        ],
        "retired (409 machine_retired)": [
          "features/staff/panels/machine/OverviewTab.lifecycle.test.tsx > a retired machine is read-only and says how to change it"
        ],
        "retire refused: live work (409 machine_has_live_work)": [
          "features/staff/panels/machine/OverviewTab.lifecycle.test.tsx > explains a retire refused for live work in plain words",
          "features/staff/panels/machine/OverviewTab.lifecycle.test.tsx > 409 %o"
        ]
      }
    },
    "features/staff/panels/machine/PoolColourSelector.tsx": {
      "flow": "Choose a consumable pool's colour or add a custom colour to the machine type",
      "states": {
        "type lists colours": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > marks the chosen colour as pressed and passes the swatch hex when another is picked"
        ],
        "type lists none": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > falls back to a free-text colour when the type lists none"
        ],
        "role: cannot configure types": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > offers adding a colour only to someone allowed to configure machine types"
        ],
        "custom colour: blank / duplicate": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > refuses a blank or duplicate custom colour before calling the server"
        ],
        "custom colour: saved / refused": [
          "features/staff/panels/machine/MachineDevices.states.test.tsx > saves a new colour onto the type, selects it, and shows a refused save"
        ]
      }
    },
    "features/staff/panels/machine/PrinterServiceConsole.tsx": {
      "flow": "Printer service console job actions",
      "states": {
        "queued / running": [
          "features/staff/panels/machine/ServiceConsoleCancel.test.tsx > shows the server ETA in the row and cancels through a confirmation, then refetches"
        ],
        "report": [
          "features/staff/panels/machine/PrinterServiceConsole.test.tsx > renders the printer-specific report response without crashing the staff console"
        ]
      }
    },
    "features/staff/panels/machine/PublicMachineDisclosure.tsx": {
      "flow": "Choose which machine details are public",
      "states": {
        "field on / off": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > adds a field to the public list when ticked and removes it when cleared"
        ],
        "refused": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > shows a refused change"
        ]
      }
    },
    "features/staff/panels/machine/SharedConsumablesSection.tsx": {
      "flow": "Adjust a shared consumable pool's stock and visibility",
      "states": {
        "stock bands": [
          "features/staff/panels/machine/SharedConsumablesSection.test.tsx > shows danger, warning and success stock bands with proportions and labelled colours"
        ],
        "adjust": [
          "features/staff/panels/machine/SharedConsumablesSection.test.tsx > patches requester visibility and adjusts stock through an inline form"
        ]
      }
    },
    "features/staff/panels/machine/UsageTab.tsx": {
      "flow": "Log hours of use against a machine",
      "states": {
        "hours entered": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > keeps Add usage disabled until hours are entered and sends the trimmed note"
        ],
        "empty / viewer / refused": [
          "features/staff/panels/machine/MachinePanels.states.test.tsx > says no usage is logged yet, hides the form from a viewer and shows a refused entry"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterBindings.tsx": {
      "flow": "Bind or unbind a target (machine, shelf, door, box) to a bridge",
      "states": {
        "bind": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > binds a machine with the chosen capability and resets the form once it saved",
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > binds a machine and shows binding_exists in plain words"
        ],
        "capability switch off": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > offers a capability only while its child switch is on"
        ],
        "adapter declared nothing / nothing bound": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > says the adapter has not declared anything yet and keeps Bind disabled"
        ],
        "door target": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > needs a door name or the bridge's name before a door can be bound"
        ],
        "unbind": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > unbinds only after a confirmation that warns queued commands are dropped"
        ],
        "revoked adapter / refused": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > shows a refused unbind and, on a revoked adapter, offers neither bind nor unbind"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterControls.tsx": {
      "flow": "Pause, resume, cancel, power or unlock a bound target",
      "states": {
        "no control capability": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > renders nothing for a target that can neither be controlled nor unlocked"
        ],
        "destructive control": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > warns that cancel can stop work in progress and sends nothing until confirmed"
        ],
        "confirmed control": [
          "features/staff/panels/machine/adapters/stopConfirmed.screens02b.test.tsx > Pause acts on the first press; cancelling and cutting the power ask, and the question never waits (decision 2352)"
        ],
        "door unlock": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > unlocks a door only after a confirmation that names the seconds"
        ],
        "adapter offline / refused": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > closes the dialog and explains an offline adapter when the command is refused"
        ],
        "revoked adapter": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > disables every control on a revoked adapter"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterCredentials.tsx": {
      "flow": "Add or disable a member's NFC tag or PIN for doors and machines",
      "states": {
        "active / locked / disabled": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > tells active, locked and disabled credentials apart and offers disabling only on the living ones"
        ],
        "disable": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > disables a credential after a confirmation and shows a refusal beside it"
        ],
        "add (write-only secret)": [
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > adds a credential with a write-only secret"
        ],
        "weak PIN refused": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > explains a PIN that is too easy to guess and keeps what was typed"
        ],
        "empty": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > says there are none yet when the space has no credentials"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterDetail.tsx": {
      "flow": "Revoke an adapter and move between its tabs",
      "states": {
        "revoked adapter": [
          "features/staff/panels/machine/adapters/AdapterDetail.states.test.tsx > shows a revoked adapter with a banner and no way to revoke it again"
        ],
        "revoke: confirmation / refused": [
          "features/staff/panels/machine/adapters/AdapterDetail.states.test.tsx > revokes only after a confirmation and shows a refusal as a banner"
        ],
        "tabs follow the capabilities": [
          "features/staff/panels/machine/adapters/AdapterDetail.states.test.tsx > offers the shelf pointer tab only for an adapter that can calibrate or indicate"
        ],
        "switches off": [
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > hides the credentials tab and the watch tab while their switches are off"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterDiagnostics.tsx": {
      "flow": "Request an adapter's log bundle",
      "states": {
        "health and bundle": [
          "features/staff/panels/machine/adapters/AdapterMedia.test.tsx > shows health and firmware and asks for a log bundle"
        ],
        "no diagnostics target": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > says no target reports diagnostics when none of the bindings does"
        ],
        "requested / offline refusal": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > confirms a requested bundle, and explains a refusal from an offline adapter"
        ],
        "artifacts switch off": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > will not ask for a bundle while the artifacts switch is off"
        ],
        "telemetry samples dropped": [
          "features/staff/panels/machine/adapters/AdapterDiagnostics.dropped.test.tsx > says how many samples were dropped because the limit was reached",
          "features/staff/panels/machine/adapters/AdapterDiagnostics.dropped.test.tsx > shows nothing when none were dropped"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterEnroll.tsx": {
      "flow": "Enrol a new bridge and show its one-time token",
      "states": {
        "unnamed bridge / cancel": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > keeps Enrol bridge disabled until the bridge has a name, and Cancel never calls the server"
        ],
        "enrolled / bridge limit refused": [
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > enrols a bridge once, shows the one-time token, and explains the bridge limit on 409"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterJobs.tsx": {
      "flow": "Send a running job to a bridge and apply or review its reported result",
      "states": {
        "send and approve": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > sends a running job, lists this binding's jobs from its own route, filters by state, and approves a reported result"
        ],
        "no jobs": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > says no jobs match and keeps Send disabled until a running job is chosen"
        ],
        "adapter offline refusal": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > explains an offline adapter when sending a running job is refused"
        ],
        "needs review": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > offers review and apply for a job that needs review and shows the adapter's error with it"
        ],
        "revoked adapter": [
          "features/staff/panels/machine/adapters/AdapterAccess.states.test.tsx > disables sending on a revoked adapter"
        ]
      }
    },
    "features/staff/panels/machine/adapters/JobCancel.tsx": {
      "flow": "Call one job back from a bridge",
      "states": {
        "asks first": [
          "features/staff/panels/machine/adapters/AdapterBindings.states.test.tsx > warns that cancel can stop work in progress and sends nothing until confirmed"
        ],
        "never fetched": [
          "features/staff/panels/machine/adapters/stopConfirmed.screens02b.test.tsx > a job that no bridge ever fetched is cancelled at once"
        ],
        "maybe started": [
          "features/staff/panels/machine/adapters/stopConfirmed.screens02b.test.tsx > a job the bridge may have started counts as cancelled only when the bridge says so"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterWatch.tsx": {
      "flow": "Open, snapshot and stop a camera watch",
      "states": {
        "start and stop": [
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > starts a watch with the audit notice and revokes only after a danger confirmation"
        ],
        "no camera": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > says no camera is bound when none of the targets can stream or snapshot"
        ],
        "recording switch / open-watch limit": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > offers recording only while its switch is on, and explains the open-watch limit when starting is refused"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AdapterWebhook.tsx": {
      "flow": "Set, rotate, turn off or re-enable an adapter's wake-up webhook",
      "states": {
        "none yet / first save": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > says the bridge polls when no webhook exists and saves a first one"
        ],
        "secret shown once": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > shows the webhook secret once, after a rotation too, and lists deliveries"
        ],
        "rotate confirmation": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > rotates the secret only after confirming that the old one stops working at once"
        ],
        "self-disabled": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > offers turning it off only while enabled, and a re-enable once it switched itself off"
        ],
        "private URL refused": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > shows a refused private address in plain words",
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > explains a refused private URL and re-saves a self-disabled webhook to re-enable it"
        ],
        "create with names only": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > creates a webhook with names-only opted in and reveals the secret on creation"
        ]
      }
    },
    "features/staff/panels/machine/adapters/AudioControls.tsx": {
      "flow": "Choose sound for a camera watch and use mute and push-to-talk",
      "states": {
        "no audio capability": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > shows no sound options at all for a camera without audio"
        ],
        "listen / recording notice": [
          "features/staff/panels/machine/adapters/AdapterMedia.test.tsx > asks for the audio-recording notice only when audio is on and recording was chosen"
        ],
        "talk implies listen": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > makes push-to-talk imply listening and locks the listen box while it is on"
        ],
        "push-to-talk held": [
          "features/staff/panels/machine/adapters/AdapterMedia.test.tsx > push-to-talk signals only while the button is held and shows a clear indicator"
        ],
        "signal refused / unmute": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > shows a failed talk signal as an alert and unmutes through the mute button"
        ]
      }
    },
    "features/staff/panels/machine/adapters/ShelfCalibrate.tsx": {
      "flow": "Jog or aim the pointer, save or clear a shelf position",
      "states": {
        "save a position": [
          "features/staff/panels/machine/adapters/AdaptersScreen.test.tsx > saves a calibrated position from the reported pose"
        ],
        "no reported position": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > explains that the pointer has not reported a position and disables Save until a target is chosen"
        ],
        "jog refused / clear position": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > asks before clearing a saved position and shows a refused jog"
        ]
      }
    },
    "features/staff/panels/machine/adapters/ShelfWalk.tsx": {
      "flow": "Walk the shelves and indicate one location with the pointer",
      "states": {
        "calibrated locations": [
          "features/staff/panels/machine/adapters/AdapterExtras.test.tsx > walks the shelves one location at a time and skips the one without a saved position"
        ],
        "location without a saved position": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > walks past a location without a saved position with a note instead of pointing"
        ],
        "no storage locations": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > says there are no storage locations yet when no item has one"
        ],
        "indicate: no target / uncalibrated": [
          "features/staff/panels/machine/adapters/AdapterWatch.states.test.tsx > keeps Indicate disabled until a target is chosen and explains an uncalibrated place"
        ]
      }
    },
    "features/staff/panels/machine/integrations/printerApi.ts": {
      "flow": "Bind a printer, send and apply printer jobs, and switch a type's printer integration",
      "states": {
        "bindings: create / patch / remove": [
          "features/staff/panels/machine/integrations/printerApi.states.test.tsx > creates, patches and removes a binding on their own routes and refreshes the bindings list"
        ],
        "binding refused": [
          "features/staff/panels/machine/integrations/printerApi.states.test.tsx > surfaces a duplicate-binding refusal"
        ],
        "jobs: send and apply": [
          "features/staff/panels/machine/integrations/printerApi.states.test.tsx > sends a job, then applies a reported result, caching the job and refreshing the list"
        ],
        "apply refused": [
          "features/staff/panels/machine/integrations/printerApi.states.test.tsx > surfaces a refused apply without caching a job"
        ],
        "type integration: add / off / remove": [
          "features/staff/panels/machine/integrations/printerApi.states.test.tsx > adds the printer agent, switches it off and removes it, refreshing the connections and live status"
        ]
      }
    },
    "features/staff/panels/machine/jobConsumablesApi.ts": {
      "flow": "Record a job's estimated or actual consumables",
      "states": {
        "estimate": [
          "features/staff/panels/machine/machineApis.states.test.tsx > posts the estimate phase to the job's consumables route and caches the answer"
        ],
        "actual: still missing required": [
          "features/staff/panels/machine/machineApis.states.test.tsx > keeps the still-missing required list from an actual-phase answer"
        ],
        "refused": [
          "features/staff/panels/machine/machineApis.states.test.tsx > surfaces a refusal and leaves the cached record untouched"
        ]
      }
    },
    "features/staff/panels/machine/machineDowntimeApi.ts": {
      "flow": "Edit the open downtime period of a machine",
      "states": {
        "open period": [
          "features/staff/panels/machine/machineApis.states.test.tsx > patches the open period and replaces the cached downtime with the answer"
        ],
        "no open period / refused": [
          "features/staff/panels/machine/machineApis.states.test.tsx > passes a refusal through when the machine has no open period"
        ]
      }
    },
    "features/staff/panels/machine/machineJobsApi.ts": {
      "flow": "Move a machine job through its statuses (quote, start, complete, fail, reorder) from the job board",
      "states": {
        "queued / quoted": [
          "features/staff/panels/machine/jobActionBody.test.ts > prefills from the member estimate and the pre-assigned machine",
          "features/staff/panels/machine/JobActionDialog.consumables.test.tsx > rejects a fractional sheet count and sends estimates with a quote"
        ],
        "running -> complete (consumables required)": [
          "features/staff/panels/machine/JobActionDialog.consumables.test.tsx > blocks completing until the required consumable is recorded, then sends profile_consumptions",
          "features/staff/panels/machine/JobActionDialog.consumables.test.tsx > does not block completing when the required amount was already recorded"
        ],
        "running -> failed": [
          "features/staff/panels/machine/jobActionBody.test.ts > sends fail code and fault, and the override only when ticked"
        ],
        "incomplete form": [
          "features/staff/panels/machine/jobActionBody.test.ts > blocks incomplete forms"
        ],
        "reorder (same urgency only)": [
          "features/staff/panels/machine/JobBoard.gap.test.tsx > drags a job onto another to reorder it through the same endpoint, and announces it",
          "features/staff/panels/machine/JobBoard.gap.test.tsx > refuses itself and a job of another urgency"
        ],
        "payment due": [
          "features/staff/panels/machine/JobBoardCard.settle.test.tsx > lets the Machine Manager record the job's cash and waive it on the card",
          "features/staff/panels/machine/JobBoardCard.settle.test.tsx > shows no settle control on a paid job or to a role without authority"
        ],
        "role: technician": [
          "features/staff/panels/machine/JobBoardCard.settle.test.tsx > hides it from a Technician"
        ]
      }
    },
    "features/staff/panels/machine/maintenanceApi.ts": {
      "flow": "Create, edit and deactivate maintenance schedules, log service and attach documents",
      "states": {
        "create schedule": [
          "features/staff/panels/machine/machineApis.states.test.tsx > creates a schedule on the machine's route and refreshes schedules, the dashboard and the lockout"
        ],
        "edit / deactivate": [
          "features/staff/panels/machine/machineApis.states.test.tsx > patches only the changed schedule fields and deactivates through its own route"
        ],
        "log service": [
          "features/staff/panels/machine/machineApis.states.test.tsx > logs a service and refreshes the logs, schedules, machine, lockout and downtime"
        ],
        "document upload": [
          "features/staff/panels/machine/machineApis.states.test.tsx > presigns a document with a generic type when the file has none and finalizes with its original name"
        ],
        "document open": [
          "features/staff/panels/machine/machineApis.states.test.tsx > opens a document's signed link in a new tab without leaking the opener"
        ],
        "refused": [
          "features/staff/panels/machine/machineApis.states.test.tsx > surfaces a refused log and does not refresh anything"
        ]
      }
    },
    "features/staff/panels/machine/sessions/SessionSettingsEditor.tsx": {
      "flow": "Set the per-type maximum session length",
      "states": {
        "type settings": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > saves the per-type maximum length"
        ]
      }
    },
    "features/staff/panels/machine/sessions/SessionsScreen.tsx": {
      "flow": "Check, correct, assign and stop machine sessions",
      "states": {
        "review": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > lists sessions to check and corrects the time with a reason",
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > confirms a session under review"
        ],
        "unattributed": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > offers Assign for an unattributed device session and Stop for a live one"
        ],
        "live": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > asks before stopping someone's live session and sends one stop"
        ]
      }
    },
    "features/staff/panels/machine/sessions/StaffSessionCard.tsx": {
      "flow": "Stop a live machine session from its card",
      "states": {
        "live": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > asks before stopping someone's live session and sends one stop"
        ],
        "unattributed": [
          "features/staff/panels/machine/sessions/SessionsScreen.test.tsx > offers Assign for an unattributed device session and Stop for a live one"
        ],
        "closed": {
          "na": "A closed session's card offers no stop or assign (the list shows it read-only); its correction is SessionsScreen's review flow."
        }
      }
    },
    "features/staff/panels/machine/typeWizard/IntakeFieldsEditor.tsx": {
      "flow": "Edit the questions a member answers when requesting a job",
      "states": {
        "invalid field list": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > explains an invalid field list in words and disables saving, for a duplicate key and a choice with no choices"
        ],
        "saved / all removed": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > loads the saved fields, saves an empty object once they are all removed, and confirms"
        ],
        "new unnamed field / refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > blocks saving a new unnamed field and shows a refused save"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/StepAccess.tsx": {
      "flow": "Open every machine of a type to all members or require access",
      "states": {
        "machines of the type exist": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > opens every machine of the type to all members, ignoring other types, and says when there are none"
        ],
        "no machines of the type": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > opens every machine of the type to all members, ignoring other types, and says when there are none"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/StepBasics.tsx": {
      "flow": "Create or edit a machine type's name, icon, metering and booking",
      "states": {
        "new blank type": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > creates a blank type from the name, deriving its slug until the slug is edited"
        ],
        "existing type": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > fixes the slug of an existing type and saves an edit as a patch of the capability config"
        ],
        "built-in type": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > locks a built-in type and explains why"
        ],
        "refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > shows a refused create without calling onSaved"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/StepMaintenance.tsx": {
      "flow": "Create the template's maintenance checklist on every machine of the type",
      "states": {
        "machines exist": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > creates a checklist item on every machine of the type once, then marks it created"
        ],
        "no checklist / refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > says a template with no checklist adds nothing and shows a refused schedule"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/StepNotifications.tsx": {
      "flow": "Machine type notification rules",
      "states": {
        "no rule": [
          "features/staff/panels/machine/typeWizard/StepNotifications.test.tsx > lists only the rules narrowed to this type and suggests events from the template"
        ],
        "add": [
          "features/staff/panels/machine/typeWizard/StepNotifications.test.tsx > adds a type-narrowed rule and sends every other rule for the event back unchanged"
        ],
        "remove": [
          "features/staff/panels/machine/typeWizard/StepNotifications.test.tsx > removes only the chosen type-narrowed rule"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/StepPricing.tsx": {
      "flow": "Set a machine type's rate and flat fee",
      "states": {
        "charges on": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > saves pricing from the typed values and confirms, with the template's charge-by as a hint"
        ],
        "refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > shows a refused pricing save"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/TypeDocuments.tsx": {
      "flow": "Upload, open and delete a machine type's documents",
      "states": {
        "upload": [
          "features/staff/panels/machine/typeWizard/StepDocuments.test.tsx > uploads through presign, then storage, then attach, with the member-visible choice"
        ],
        "upload refused": [
          "features/staff/panels/machine/typeWizard/StepDocuments.test.tsx > shows a storage or limit refusal from the attach step"
        ],
        "delete": [
          "features/staff/panels/machine/typeWizard/StepDocuments.test.tsx > deletes a document after confirming"
        ],
        "no documents": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > says no documents yet and keeps Upload disabled until a file is chosen"
        ],
        "open refused": [
          "features/staff/panels/machine/typeWizard/wizardSteps.states.test.tsx > shows a refused open of a document"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/consumablesApi.ts": {
      "flow": "Create, edit and remove a machine type's consumable profile rows",
      "states": {
        "create / patch / remove": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > creates, patches and removes a profile consumable and refreshes the profile each time"
        ],
        "already used (deactivated) / refused": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > returns the deactivated outcome for a consumable already used by a job, and surfaces a refusal"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/templatesApi.ts": {
      "flow": "Save, delete and apply machine type templates",
      "states": {
        "save / delete": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > saves a template and removes one by an encoded key, refreshing the template list"
        ],
        "apply to new or existing type": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > applies a template to a new type or an existing one and refreshes the machine types and their consumables"
        ],
        "refused": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > surfaces a refused template delete"
        ]
      }
    },
    "features/staff/panels/machine/typeWizard/typeSetupApi.ts": {
      "flow": "Save a machine type's booking and training setup",
      "states": {
        "save setup": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > saves a partial setup, caches the saved setup and asks the member guide to reload"
        ],
        "apply booking defaults": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > applies the booking defaults to the type's spaces"
        ],
        "document upload": [
          "features/staff/panels/machine/typeWizard/typeWizardApis.states.test.tsx > uploads a document through a form POST, then records it, and stops with a clear error when storage refuses"
        ]
      }
    },
    "features/staff/panels/machine/useMachineStatus.ts": {
      "flow": "Quick machine status change (idle <-> running) from the machine drawer",
      "states": {
        "idle": [
          "features/staff/panels/machine/MachineDrawer.status.test.tsx > an idle machine offers Mark running and refreshes the fleet after the change"
        ],
        "running": [
          "features/staff/panels/machine/MachineDrawer.status.test.tsx > a running machine offers Mark idle"
        ],
        "maintenance / offline": [
          "features/staff/panels/machine/MachineDrawer.status.test.tsx > a machine in %s offers no quick toggle (it leaves that state through its own flow)"
        ],
        "role: cannot operate": [
          "features/staff/panels/machine/MachineDrawer.status.test.tsx > a viewer who cannot operate the machine gets no status control"
        ],
        "refused": [
          "features/staff/panels/machine/MachineDrawer.status.test.tsx > shows a refused change as an alert"
        ]
      }
    },
    "features/staff/panels/machine/workOrders/workOrdersApi.ts": {
      "flow": "Create, move and assign machine work orders",
      "states": {
        "create (takes machine down)": [
          "features/staff/panels/machine/workOrders/workOrdersApi.states.test.tsx > creates an order that takes the machine down and refreshes work orders, machines and downtime"
        ],
        "move to done": [
          "features/staff/panels/machine/workOrders/workOrdersApi.states.test.tsx > moves an order to done with its resolution, cost and parts note"
        ],
        "assign / unassign": [
          "features/staff/panels/machine/workOrders/workOrdersApi.states.test.tsx > assigns and unassigns through the same route with a null assignee"
        ],
        "refused": [
          "features/staff/panels/machine/workOrders/workOrdersApi.states.test.tsx > surfaces a refused move and refreshes nothing"
        ]
      }
    },
    "features/staff/repairs/MaintenanceView.tsx": {
      "flow": "Edit an item's maintenance schedule",
      "states": {
        "active": [
          "features/staff/repairs/MaintenanceView.test.tsx > edits an item schedule with PATCH subject-maintenance"
        ],
        "paused / role: technician": [
          "features/staff/repairs/MaintenanceView.test.tsx > shows paused schedules to managers only, and no Edit to technicians"
        ]
      }
    },
    "features/staff/repairs/repairsApi.ts": {
      "flow": "Move a repair issue through its steps, open one, flag items out of service",
      "states": {
        "step posted": [
          "features/staff/repairs/repairsApi.states.test.tsx > posts a step to its own route, caches the returned issue and refreshes repairs, work orders and procurement"
        ],
        "step without a body": [
          "features/staff/repairs/repairsApi.states.test.tsx > sends an empty body when a step needs none, such as closing a fixed issue"
        ],
        "refused transition": [
          "features/staff/repairs/repairsApi.states.test.tsx > surfaces a refused transition and keeps the cached issue"
        ],
        "open issue": [
          "features/staff/repairs/repairsApi.states.test.tsx > opens an issue on the space's route and refreshes the repair lists"
        ],
        "out of / back in service": [
          "features/staff/repairs/repairsApi.states.test.tsx > flags a machine or room out of service and refreshes machines and room outages; a back-in-service call carries no reason"
        ],
        "photo upload / too large": [
          "features/staff/repairs/repairsApi.states.test.tsx > infers a missing photo MIME type, uploads the bytes and returns the token to attach",
          "features/staff/repairs/repairsApi.states.test.tsx > refuses a photo over the server's limit before uploading any bytes"
        ]
      }
    },
    "features/supervised-sessions/api.ts": {
      "flow": "Open a supervised session, add supervisees, record uses and close it",
      "states": {
        "open session": [
          "features/supervised-sessions/api.states.test.tsx > opens a session on the machine's route, caches it and refreshes every supervised list"
        ],
        "supervisees": [
          "features/supervised-sessions/api.states.test.tsx > adds and removes a supervisee, caching the session each time"
        ],
        "uses and close": [
          "features/supervised-sessions/api.states.test.tsx > starts and ends a person's use without overwriting the session cache with a use, then closes the session"
        ],
        "refused (machine in use)": [
          "features/supervised-sessions/api.states.test.tsx > surfaces a refusal such as a machine already in use and caches nothing"
        ]
      }
    },
    "features/machine-jobs/JobChangesPanel.tsx": {
      "flow": "Answer staff's request for changes to a machine job, with a note and new files",
      "states": {
        "not in needs-changes": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > renders nothing unless staff asked for changes"
        ],
        "reply sent": [
          "features/machine-jobs/MachineJobPage.test.tsx > shows the staff message and sends the member's reply"
        ],
        "empty reply / files unavailable": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > keeps Send disabled until the member writes a reply, and says files cannot be added when the type is unknown"
        ],
        "refused": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > shows a refused reply and keeps what the member wrote"
        ]
      }
    },
    "features/machine-jobs/JobConsumablesReportCard.tsx": {
      "flow": "Report what the member's own job used, once per consumable",
      "states": {
        "nothing reportable": [
          "features/machine-jobs/JobConsumablesReportCard.test.tsx > renders nothing when the type lets members report nothing"
        ],
        "whole units / fractions": [
          "features/machine-jobs/JobConsumablesReportCard.test.tsx > refuses fractions for whole units and sends only filled rows"
        ],
        "already recorded": [
          "features/machine-jobs/JobConsumablesReportCard.test.tsx > shows recorded amounts instead of a field"
        ],
        "refused": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > shows a refused report as a message and keeps Report use available for another try"
        ]
      }
    },
    "features/machine-jobs/JobQuoteCard.tsx": {
      "flow": "Approve or decline a machine job quote",
      "states": {
        "not quoted": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > renders nothing for a job that is neither quoted nor awaiting payment"
        ],
        "quote sent: approve": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > sends the shown digest on approve",
          "features/machine-jobs/MachineJobPage.payments.test.tsx > refreshes the member's payments after the quote is approved"
        ],
        "price changed": [
          "features/machine-jobs/MachineJobPage.test.tsx > re-asks with the new quote when the price changed, then approves its digest"
        ],
        "quote expired": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > disables approving an expired quote and tells the member to ask for a new one"
        ],
        "decline": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > declines only after a confirmation that nothing is charged, and shows a refused decline"
        ],
        "other refusal": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > shows a non-price refusal of an approval as a message, not as a changed price"
        ],
        "awaiting payment": [
          "features/machine-jobs/JobMemberCards.states.test.tsx > offers the payment link once the quote was approved and the job awaits payment"
        ]
      }
    },
    "features/machine-jobs/MemberJobWatch.tsx": {
      "flow": "Watch the member's own running job through its camera",
      "states": {
        "watch opened": [
          "features/machine-jobs/MemberJobWatch.test.tsx > opens a watch on the member's own job and shows the five-minute notice"
        ],
        "countdown": [
          "features/machine-jobs/MemberJobWatch.test.tsx > keeps the per-second countdown out of every live region and speaks only at milestones (UX-PRO K1)"
        ],
        "no camera": [
          "features/machine-jobs/MemberJobWatch.test.tsx > says plainly when the machine has no camera to watch"
        ]
      }
    },
    "features/machine-jobs/useJobRequest.ts": {
      "flow": "Submit a new machine job request with its files",
      "states": {
        "capability off": [
          "features/machine-jobs/JobRequestPage.test.tsx > offers no new job flow when the job-request capability is off"
        ],
        "submit succeeds": [
          "features/machine-jobs/JobRequestPage.test.tsx > preselects the printer, flags a wrong file, then stages, submits and opens the job"
        ],
        "presence refusal / retry": [
          "features/machine-jobs/JobRequestPage.test.tsx > explains a presence refusal and re-uses the staged file on retry"
        ],
        "file refused": [
          "features/machine-jobs/JobRequestPage.test.tsx > returns to the files step with each refused file's own error"
        ],
        "service turned off mid-upload": [
          "features/machine-jobs/JobRequestPage.test.tsx > does not submit when Machine service turns off during upload"
        ],
        "signed out / no jobs taken": [
          "features/machine-jobs/JobRequestPage.test.tsx > asks a signed-out visitor to sign in, and says when the space takes no jobs"
        ]
      }
    },
    "features/machine-sessions/UseMachinePage.tsx": {
      "flow": "Start and stop the member's own machine session",
      "states": {
        "idle: start with shown rate": [
          "features/machine-sessions/UseMachinePage.test.tsx > shows the frozen rate and rules, then starts with the digest it showed"
        ],
        "start refused": [
          "features/machine-sessions/UseMachinePage.test.tsx > explains a refusal in words and keeps Start disabled"
        ],
        "live session: stop": [
          "features/machine-sessions/UseMachinePage.test.tsx > shows the live session with Stop instead of Start"
        ]
      }
    },
  },
};
