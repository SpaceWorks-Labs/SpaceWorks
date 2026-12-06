"""Lane C inventory shard, part 7 (C2): member groupings and loan fee waivers (list witnesses), by the production writers.

Importing never touches the database. `groupings.services.create_dimension` / `create_value` / `assign.set_member_value` place the
actor's OWN community membership in a join-time dimension; `pricing.waivers.waive_loan` writes the waiver. The community membership
row of the actor is the one `test_inv_lane_b_02_D07.committed_world` writes (a `member`-role membership beside the staff track).
"""
MARK = "d07-lane-c7"
GROUPING_ROUTES = frozenset({"member-my-groupings"})
WAIVER_ROUTES = frozenset({"loan-fee-waivers"})


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def community_membership(world):
    from apps.makerspaces.models import MakerspaceMembership
    row = MakerspaceMembership.objects.filter(makerspace=world.space, user=world.actor, status="active").first()
    if row is None:
        with _admitted(world):
            row = MakerspaceMembership.objects.create(
                user=world.actor, makerspace=world.space, role=MakerspaceMembership.Role.CUSTOM, status="active",
                assigned_role=world.space.roles.get(slug="member"))
    return row


def grouping_value(world):
    from apps.groupings import services
    from apps.groupings.models import GroupingDimension, GroupingValue
    dimension = GroupingDimension.objects.filter(makerspace=world.space, name=MARK).first()
    with _admitted(world):
        if dimension is None:
            dimension = services.create_dimension(world.actor, world.space, name=MARK, kind="list", ask_on_join=True)
        return GroupingValue.objects.filter(dimension=dimension, name=MARK).first() or services.create_value(
            world.actor, dimension, name=MARK)


def facts(operation, world):
    if operation.bare_name == "admin-staff-grouping-scope" and operation.method == "PUT":
        return {"value_ids": [grouping_value(world).pk]}
    return {}


def my_groupings(operation, world):
    if operation.bare_name not in GROUPING_ROUTES:
        return {}
    from apps.groupings import assign, services
    from apps.groupings.models import GroupingDimension, GroupingValue
    membership = community_membership(world)
    dimension = GroupingDimension.objects.filter(makerspace=world.space, name=MARK).first()
    with _admitted(world):
        if dimension is None:
            dimension = services.create_dimension(world.actor, world.space, name=MARK, kind="list", ask_on_join=True)
        value = GroupingValue.objects.filter(dimension=dimension, name=MARK).first() or services.create_value(
            world.actor, dimension, name=MARK)
        assign.set_member_value(world.actor, membership, dimension.pk, value.pk)
    return {}


def fee_waiver(operation, world):
    if operation.bare_name not in WAIVER_ROUTES or operation.method != "GET":  # the POST (a new waiver) needs NONE to exist
        return {}
    from apps.payments.models import LoanFeeWaiver
    from apps.payments.pricing.waivers import waive_loan
    request = world.objects["hardware_requests.HardwareRequest"]
    if not LoanFeeWaiver.objects.filter(request=request).exists():
        with _admitted(world):
            waive_loan(request, world.actor, components=(), reason=MARK + " goodwill")
    return {"request_id": request.pk}


BUILDERS = (my_groupings, fee_waiver)
FACTS = (facts,)
