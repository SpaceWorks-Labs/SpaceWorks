"""Staff routes of `tenant_migration` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "tenant_migration.views_selfhost_move.SelfHostMoveRequestView.get": ("person | permission",
        "The Space Manager or superadmin reads the request state and its two notes; no member data, archive or download."),
    "tenant_migration.views_selfhost_move.SelfHostMoveRequestView.post": ("person | unit",
        "The move takes every account, so staff limited to one unit are refused (decision 2304)."),
}
