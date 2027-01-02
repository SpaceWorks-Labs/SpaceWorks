"""Retained rows for the round 11 cases (see `r11_cases_census_D13`). Imports Django lazily, inside each seed."""


def seed_r11(space, key, seed):
    if seed.startswith('off:'):
        from tests.census.switches_census_D13 import set_feature
        set_feature(space, seed[4:], on=False)
    elif seed == 'failed_email':
        from apps.integrations.models import EmailLog
        EmailLog.objects.create(makerspace=space, to_email='d13-r11@example.com', subject='d13', status='failed')
    elif seed == 'email_log':
        from apps.integrations.models import EmailLog
        EmailLog.objects.create(makerspace=space, to_email='d13-r11@example.com', subject='d13', status='sent')
    elif seed == 'inbox_row':
        from uuid import uuid4
        from apps.notifications.models_inbox import NotificationInboxRow
        from tests.census.usage_world_census_D13 import person
        NotificationInboxRow.objects.create(makerspace=space, user=person('d13-r11-inbox'),
                                            feature='hardware_requests', event='accepted', event_key=uuid4(),
                                            title='d13')
    elif seed == 'asset_warranty':
        from datetime import date
        from apps.inventory.models import InventoryAsset
        from apps.warranty.models import Warranty
        from tests.return_helpers import make_product
        asset = InventoryAsset.objects.create(makerspace=space, product=make_product(space, 'Warranty item'),
                                              asset_tag='d13-r11', status='available')
        Warranty.objects.create(makerspace=space, asset=asset, warranty_expires_on=date.today())
    elif seed == 'maintenance_overdue':
        from datetime import date, timedelta
        from apps.maintenance.models import MaintenanceSchedule
        from tests.census.usage_world_census_D13 import machine
        MaintenanceSchedule.objects.create(machine=machine(space)[1], description='d13', interval_days=30,
                                           next_due=date.today() - timedelta(days=1))
    elif seed == 'machine_warranty':
        from datetime import date
        from apps.warranty.models import Warranty
        from tests.census.usage_world_census_D13 import machine
        Warranty.objects.create(makerspace=space, machine=machine(space)[1], warranty_expires_on=date.today())
    elif seed == 'member_with_email':
        from tests.accounts.account_factories import make_membership
        from tests.census.usage_world_census_D13 import person
        make_membership(person('d13-r11-member'), space)
    elif seed == 'booking':
        from tests.accounts.deletion_factories import booking
        from tests.census.usage_world_census_D13 import person
        booking(person('d13-r11-booker'), space)
    elif seed == 'tobuy':
        from apps.procurement.models import ToBuyItem
        from tests.census.usage_world_census_D13 import machine
        ToBuyItem.objects.create(makerspace=space, kind='hardware', name='d13 hardware item')
        ToBuyItem.objects.create(makerspace=space, kind='printing', name='d13 printing item',
                                 machine_type=machine(space)[0])
    else:
        from tests.census.dashboard_cases_census_D13 import seed_any
        seed_any(space, key, seed)
