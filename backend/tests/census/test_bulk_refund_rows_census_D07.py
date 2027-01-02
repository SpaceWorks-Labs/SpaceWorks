"""Final integration: the two refund-case routes classified last (decisions 1076-1078) and the `hidden_as` marker."""
from tests.census.adapters import d07_kinds_r14a as kind

BASE = ("base:view_finance", "base:manage_bookings")


def test_hidden_as_marker_overrides_only_the_hidden_half():
    clauses = (("area_object", BASE + ("area:manage_bookings", "hidden_as:409:bulk_failed")),)
    assert kind.hidden_override(clauses, "hidden") == (409, "bulk_failed")
    assert kind.hidden_override(clauses, "refused") is None  # the base-action gate still answers 403
    assert kind.hidden_override(clauses, "admitted") is None
    assert kind.hidden_override((("area_object", BASE + ("area:manage_bookings",)),), "hidden") is None  # default stays 404


def test_the_marker_does_not_change_who_is_refused_hidden_or_admitted():
    plain = (("area_object", BASE + ("area:manage_bookings",)),)
    marked = (("area_object", BASE + ("area:manage_bookings", "hidden_as:409:bulk_failed")),)
    for held in ((), {"view_finance"}, {"manage_bookings"}, {"view_finance", "manage_bookings"}):
        assert kind.verdict(plain, "x", held) == kind.verdict(marked, "x", held), held


def test_both_routes_have_a_reviewed_row():
    from tests.census.adapters.d07_authority import REVIEWED_POLICY
    assert ("apps.admin_api.bulk_decisions.RefundCaseBulkDecideView", "POST") in REVIEWED_POLICY
    assert ("apps.admin_api.views_membership_refunds.RefundCaseMembershipSuggestionView", "GET") in REVIEWED_POLICY


def test_email_stream_actions_row_equals_the_union_of_the_streams_in_source():
    """Drift pin for lane C's `EMAIL_STREAM_ACTIONS` clause: it must be exactly the union of the actions that admit any email
    stream in `views_email_templates_common.STREAM_ACTIONS`, so a stream gaining or losing an action turns this red."""
    from apps.admin_api.views_email_templates_common import STREAM_ACTIONS
    from tests.census.role_contracts_r14c_01_census_D07 import EMAIL_STREAM_ACTIONS
    union = {str(getattr(action, "value", action)) for actions in STREAM_ACTIONS.values() for action in actions}
    assert set(EMAIL_STREAM_ACTIONS) == union
    assert len(EMAIL_STREAM_ACTIONS) == len(set(EMAIL_STREAM_ACTIONS))


def test_every_inventory_lane_slot_pair_is_credited_and_every_slot_override_names_a_credited_slot():
    """Final integration (decision 1082): `SLOT_PAIRS` of every `inv_lane_*` shard reaches GENERATED_PATH_CASES, and a reviewed
    slot oracle override can only name a real path slot."""
    from tests.census.inv_lanes_D07 import merged_set, slot_oracle_overrides
    from tests.census.test_generated_objects_census_D07 import GENERATED_PATH_CASES
    assert merged_set("SLOT_PAIRS") <= GENERATED_PATH_CASES
    from tests.census.inventory_census_D07 import PARAM, operations
    slots = {(op.key, name) for op in operations() for _converter, name in PARAM.findall(op.path)}
    assert {(key, selector) for key, selector, _transport in slot_oracle_overrides()} <= slots  # only a real path slot


def test_every_slot_oracle_override_shape_normalises_to_one_form():
    """Decision 1088(1): lanes A (dict values, lazy `overrides()`), B (lazy triples), C (triples) and D (3-tuple keys with a text
    answer) all reach `slot_override` in the same form."""
    from tests.census.inv_lanes_D07 import normalise_override
    key = ("route", "GET", "/api/<int:pk>")
    nf, nm = (404, "not_found"), (403, "permission_denied")
    one = ((key, "pk", None), (nf, nm, "f:1"))
    assert normalise_override((key, "pk"), {"foreign": nf, "missing": nm, "source": "f:1", "hidden": None}) == one  # lane A
    assert normalise_override((key, "pk"), (nf, nm, "f:1")) == one  # lanes B, C
    assert normalise_override((key, "pk"), ([404, "not_found"], [403, "permission_denied"], "f:1")) == one
    assert normalise_override((key, "pk", "native"), (nf, nm, "f:1")) == ((key, "pk", "native"), (nf, nm, "f:1"))  # 3-key, tuple value
    assert normalise_override((key, "pk", "native"), ("404 not_found", "f:1")) == ((key, "pk", "native"), (nf, nf, "f:1"))  # lane D


def test_the_merged_override_table_builds_over_every_shard():
    from tests.census.inv_lanes_D07 import slot_oracle_overrides
    for (_key, selector, transport), (foreign, missing, source) in slot_oracle_overrides().items():
        assert selector and transport in (None, "browser", "native")
        assert len(foreign) == len(missing) == 2 and source


def test_shop_event_offer_event_id_binds_the_event_model_not_the_space():
    """Decision 1095(3): `_staff_events(space, actor).filter(pk=event_id)` is an Event lookup scoped by the space."""
    from apps.events.models import Event
    from apps.shop.views_event_offers import ShopEventOfferDetailView
    from tests.census.adapters.d07_models import selector_models
    assert selector_models(ShopEventOfferDetailView.put, "event_id", ShopEventOfferDetailView) == frozenset({Event})


def test_qualification_is_a_per_invocation_option_and_flag_files_are_inert(monkeypatch):
    """Decision 1105: `--inv-qualify` alone decides; a flag file holding `on` changes nothing."""
    from tests.census import inv_pins_D07 as pins
    monkeypatch.setattr(pins, "QUALIFY", frozenset())
    assert not hasattr(pins, "_flag")  # no code path reads the inert `inv_qualify*.flag` files any more
    assert pins.qualifying() is False and pins.qualifying(app="events") is False and pins.qualifying(lane="a") is False
    monkeypatch.setattr(pins, "QUALIFY", frozenset({"b"}))
    assert pins.qualifying(lane="b") and not pins.qualifying(lane="a")
    assert pins.qualifying(app="notifications") and not pins.qualifying(app="shop")  # lane b claims notifications, not shop
    pins.set_qualify("a, c")
    assert pins.QUALIFY == frozenset({"a", "c"})
    pins.set_qualify("all")
    assert pins.qualifying(app="anything") and pins.qualifying(lane="f")
    pins.set_qualify("")
    assert pins.QUALIFY == frozenset()
