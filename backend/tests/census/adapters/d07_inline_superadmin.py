"""Platform-only routes whose superadmin check is INLINE in the handler (round 14 lane C, decision 1063).

`test_role_matrix_census_D07.superadmin_only` credits a class that DECLARES `IsActiveSuperAdmin`. These handlers do the same
check in their body (`is_platform_superadmin(request.user)` / `user.role == SUPERADMIN`), so the Space Manager control can
never succeed and no tenant role can be a verdict. Each one was read; the matrix proves the premise over HTTP the same way it
does for a declared class: every catalogue role (Space Manager included) is refused exactly 403 `permission_denied`, with no
domain write and no audit row. Decision 1063 wants the permission class declared; until the product does, this reviewed table
is the census's declaration. A route leaves the table (and is classified by a real row) the day its handler admits a role.

* `MakerspaceListCreateView.create`            - `views_makerspaces.py:75`, before validation, `PermissionDenied`.
* `PiiAccessView.post` / `.delete`             - `views_pii_access.py` `_space(superadmin_only=True)`.
* `SecuritySettingLockView.put` / `.delete`    - `views_security_settings.py` `_locked_space` (`is_platform_superadmin`).
"""
INLINE_SUPERADMIN = frozenset({
    ("apps.admin_api.views_makerspaces.MakerspaceListCreateView", "POST"),
    ("apps.accounts.views_pii_access.PiiAccessView", "POST"),
    ("apps.accounts.views_pii_access.PiiAccessView", "DELETE"),
    ("apps.admin_api.views_security_settings.SecuritySettingLockView", "PUT"),
    ("apps.admin_api.views_security_settings.SecuritySettingLockView", "DELETE"),
})


def is_inline_superadmin(op):
    return op.cls is not None and (op.cls.__module__ + "." + op.cls.__qualname__, op.method) in INLINE_SUPERADMIN
