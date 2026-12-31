"""D07 hand rows for staff handlers whose authority the source deriver can no longer read. Read from the source:

* `QrScanView.post`: `scanned_qr_for_action(user, MANAGE_QR, ...)` scopes the label, `_require_qr` asks `can(MANAGE_QR)`
  in the label's space, and `record_scan` asks again under the lock; its action there depends on the `module` string.
* `CardDesignApproveView` / `RejectView` `.post`: `design_for` admits an editor or approver of the design's space
  (403 with standing, 404 without), then `designs.decide` requires whole-space rights and `approval.can_approve`
  (`APPROVE_CARD_DESIGNS`) before the design is changed; `can_approve` now walks the organisation's spaces.
* `MachineScheduleRunView.post`: the schedule is makerspace scoped, then `_require_schedule_authority` admits who may
  manage that machine or is its covering technician, before the body is validated: the machine tier (`MANAGE_MACHINES`).
"""
_C = "apps.card_designs.views_design_actions"
_APPROVE = (("all", ("approve_card_designs",)),)

ROWS = (
    ("apps.boxes.api_views_qr", "QrScanView", "POST", (("all", ("manage_qr",)), ("filter", ("manage_qr",)))),
    (_C, "CardDesignApproveView", "POST", _APPROVE),
    (_C, "CardDesignRejectView", "POST", _APPROVE),
    ("apps.maintenance.repairs.views_maintenance", "MachineScheduleRunView", "POST",
     (("machine", ("manage_machines",)),)),
)
