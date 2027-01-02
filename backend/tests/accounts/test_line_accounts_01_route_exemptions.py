from apps.accounts.route_exemptions import (
    NON_ACCOUNT_ROUTES, NON_STAFF_ROUTES, PROVIDER_ONLY_ROUTES, PUBLIC_ROUTES,
)


def test_non_staff_export_includes_all_reviewed_route_names():
    assert NON_STAFF_ROUTES == NON_ACCOUNT_ROUTES | PROVIDER_ONLY_ROUTES | PUBLIC_ROUTES
