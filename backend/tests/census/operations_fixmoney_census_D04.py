"""Reviewed time operation added by FLOW-MONEY (decisions 1119, 1137, 1149): ``shop.bundle_guard.require_bundle_shape_free``.

It refuses a change to a kit's parts / bundle mode while a bundle order that took them can still move stock; a COLLECTED order
is in scope for exactly the span ``record_return`` still accepts a return. The deadline is an INCLUSIVE elapsed ``timedelta`` of
``returns_window_days`` from ``paid_at`` (never a local calendar day, so DST and month edges do not move it). The executable proof
is ``round11_r38_02_census_D04.py`` (boundary at ``-1us``, ``0`` and ``+1us`` in all five scenarios).
"""
OPERATIONS = {
    'apps/shop/bundle_guard.py::require_bundle_shape_free': '53c401016da75324e6a416fcf1c1ccd0414f0784c76b916a215f87af44cae0d1',
}
