"""R6 lane A shard 02: machine type / access routes (identity gates, the machine tier, the cited decided-404 revoke).

* Machine types create/patch, reminder policy, pricing: module switch (404) then `rbac.is_space_manager_identity` else 403
  (an identity gate, not an action: a Machine Manager holding MANAGE_MACHINES is refused; `verdict` IDENTITY).
* Machine list / type list: `access.can_see_machines` = in-scope MANAGE_MACHINES (or a directly granted managing action,
  which no catalogue role holds) else 403; the rows narrow to the actor's machine scope: the `machine` tier.
* Access grants list: `_space` = module switch then `can(MANAGE_MACHINES)` else 403 (rows then narrow by scope).
* Access grant REVOKE: `can_grant` (the per-machine / per-type tier) refusing answers 404, which INVARIANTS decides
  ("A grant outside the caller's machine scope answers revoke with 404"); decided_404 with the citation as the 5th element.
"""
_IDENTITY = (("identity", ()),)
_A = "apps.admin_api."

ROWS = (
    (_A + "views_machine_types", "MachineTypeListCreateView", "POST", _IDENTITY),
    (_A + "views_machine_types", "MachineTypeDetailView", "PATCH", _IDENTITY),
    (_A + "views_machine_type_policy", "MachineTypePolicyView", "GET PUT", _IDENTITY),
    (_A + "views_machine_type_pricing", "MachineTypePricingListView", "GET", _IDENTITY),
    (_A + "views_machine_type_pricing", "MachineTypePricingDetailView", "PUT", _IDENTITY),
    (_A + "views_machine_types", "MachineTypeListCreateView", "GET", (("machine", ("manage_machines",)),)),
    (_A + "views_machines", "MachineListCreateView", "GET", (("machine", ("manage_machines",)),)),
    (_A + "views_machine_access", "MachineAccessView", "GET", (("all", ("manage_machines",)),)),
    (_A + "views_machine_access", "MachineAccessRevokeView", "POST", (("decided_404", ("manage_machines",)),),
     ("Machine access (decision 319)", "A grant outside the caller's machine scope answers revoke with 404")),
)
