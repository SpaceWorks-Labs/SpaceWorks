"""Round 23 (lane C, `r25c`): accounts, bookings, boxes, inventory import and card-design readers.

Each reader runs for real; the observation is the behaviour the switch changes (a typed refusal, a branch taken, a row
written, a value returned). Django is imported lazily.
"""
from tests.census.r25_c_support_census_D13 import (
    APPS, D, actor, fresh, gated, http_gated, made_staff_member, member_client, member_row, ns, person, queried,
    reached_or_refused, seed_member, space_case, surface, truthy, typed, value_case,
)

_KEY = []


def _enc_key():
    from cryptography.fernet import Fernet
    if not _KEY:
        _KEY.append(Fernet.generate_key().decode())
    return _KEY[0]


def seed_invitation(space):
    from django.test import override_settings
    from apps.accounts import services_staff_invitations as invitations
    from apps.accounts.models import User
    from tests.accounts.account_factories import make_staff
    with override_settings(API_CLIENT_ENC_KEY=_enc_key()):
        manager = make_staff(space, username='r25c-inv-manager-%d' % space.pk, password='R25c invite password 19!')
        _row, raw = invitations.issue(manager, space.pk, email='r25c-invitee@example.com', roles=['event_manager'])
    invitee = User.objects.create_user(username='r25c-invitee-%d' % space.pk, password='R25c invite password 19!',
                                       email='r25c-invitee@example.com')
    space._d13_r25c_invite = (raw, invitee)


def _lock_redeemable(space, key):
    from django.db import transaction
    from django.test import override_settings
    from apps.accounts.staff_invitation_acceptance import _lock_redeemable as lock
    raw, invitee = space._d13_r25c_invite

    def call():
        with override_settings(API_CLIENT_ENC_KEY=_enc_key()), transaction.atomic():
            return lock(invitee, raw, space.slug, space.pk)
    return gated(call, key)


def _profile_patch(space, key):
    from django.urls import reverse
    return typed(member_client(space).patch(reverse('member-account-profile', args=[space.pk]), {}, format='json'), key)


def _session_delete(space, key):
    from django.urls import reverse
    url = reverse('member-account-session-detail', args=[space.pk, 'device:00000000-0000-0000-0000-000000000000'])
    return typed(member_client(space).delete(url), key)


def _recipient(space, key):
    from django.utils import timezone
    from apps.bookings.communication_recipients import recipient_account
    user = person(space, 'booker')
    if user.email_verified_at is None or not user.email:
        from apps.accounts.models import User
        User.objects.filter(pk=user.pk).update(email='r25c-booker-%d@example.com' % space.pk, email_verified_at=timezone.now())
        user.refresh_from_db()
    return recipient_account(fresh(space), user.pk, 'd13_unknown_event') is not None


def _venue(space, key):
    from uuid import uuid4
    from rest_framework.test import APIRequestFactory
    from apps.bookings.views_venue import PublicEventVenueView
    request = APIRequestFactory().get('/api/v1/public/%s/events/x/venue/' % space.slug)
    return typed(PublicEventVenueView.as_view()(request, makerspace_slug=space.slug, public_token=uuid4()), key)


def seed_scanner(space):
    from apps.boxes.models import QrCode
    from apps.inventory.models import InventoryProduct
    from tests.return_helpers import make_product
    product = make_product(space, 'D13 r25c scanner product', is_public=True)
    InventoryProduct.objects.filter(pk=product.pk).update(public_self_checkout_enabled=True)
    space._d13_r25c_qr = QrCode.objects.create(makerspace=space, target_type='product', target_id=product.pk)


def _scanner_actions(space, key):
    from apps.boxes.api_views_eligibility import _allowed_scanner_actions
    from apps.boxes.models import QrCode
    qr = QrCode.objects.select_related('makerspace').get(pk=space._d13_r25c_qr.pk)
    actions = _allowed_scanner_actions(actor(), qr)
    return ('checkout' in actions, 'direct_handout' in actions)


def _external_assign(data):
    def call(space, key):
        return http_gated(space, key, 'post', 'qr-external-assign', data=dict(data, makerspace_id=space.pk, value='d13-r25c'))
    return call


def _bulk_import(space, key):
    from unittest import mock
    from django.core.files.uploadedfile import SimpleUploadedFile
    from rest_framework.test import APIRequestFactory
    from apps.inventory import admin_bulk_import as view

    class Session(dict):
        modified = False
    marker = {'makerspace_id': space.pk, 'rows': [], 'mapping': {}}
    seen = []

    def run(post):
        request = APIRequestFactory().post('/', post)
        request.session = Session({view.SESSION_KEY: marker})
        request.user = actor()
        with mock.patch.object(view, '_render', return_value='rendered'), \
                mock.patch.object(view.bulk_import, 'apply_import', side_effect=lambda *a, **k: seen.append('apply') or {'valid': False}), \
                mock.patch.object(view.bulk_import, 'rows_from_upload', return_value=[]), \
                mock.patch.object(view.bulk_import, 'preview_import', side_effect=lambda *a, **k: seen.append('preview') or {'mapping': {}}):
            view.bulk_import_view(ns(message_user=lambda *a, **k: None), request)
    run({'apply': '1'})
    run({'makerspace': space.pk, 'file': SimpleUploadedFile('rows.csv', b'name\n')})
    return tuple(seen)


def _wallet(kind):
    def call(space, key):
        from unittest import mock
        from apps.card_designs.switches import wallet_on
        with mock.patch('apps.card_designs.wallet.credentials.configured_platforms', return_value=['apple']):
            return wallet_on(kind, fresh(space))
    return call


def _wallet_space(space, key):
    from apps.card_designs.wallet.views_credentials import _wallet_space as call
    return surface(lambda: call(actor(), space.pk))


def _guest_wallet(space, key):
    from django.urls import reverse
    return typed(member_client(space).post(reverse('member-guest-pass-wallet', args=[space.pk, 1, 'apple'])), key)


def _staff_issue(space, key):
    from apps.card_designs.staff_card_services import issue
    return gated(lambda: issue(actor(), space._d13_r25c_staff), key)


def _auto_issue(space, key):
    from apps.card_designs.models import StaffCard
    from apps.card_designs.staff_card_hooks import after_roles_changed
    StaffCard.objects.filter(membership=space._d13_r25c_staff).delete()
    from apps.makerspaces.models import MakerspaceMembership
    staff = MakerspaceMembership.staff_tracks.select_related('makerspace').get(pk=space._d13_r25c_staff.pk)
    after_roles_changed(actor(), staff)
    return StaffCard.objects.filter(membership=staff).exists()


def _on_off(key, on):
    return (True, True) if on else (False, False)


CASES = {
    'r25c_lock_redeemable': space_case(APPS + 'accounts/staff_invitation_acceptance.py', '_lock_redeemable',
                                       ('feature:staff.invitations', 'email'), _lock_redeemable,
                                       features=('staff.invitations',), modules=('email',), seed=seed_invitation),
    'r25c_recipient_account': value_case(APPS + 'bookings/communication_recipients.py', 'recipient_account', ('email',),
                                         _recipient, modules=('bookings',)),
    'r25c_scanner_actions': D((APPS + 'boxes/api_views_eligibility.py', '_allowed_scanner_actions'),
                              ('feature:inventory.self_checkout',), _scanner_actions, _on_off,
                              features=('inventory.self_checkout',), seed=seed_scanner),
    'r25c_external_asset': space_case(APPS + 'boxes/api_views_external.py', 'ExternalQrAssignView.post', ('asset_units',),
                                      _external_assign({'asset_id': 1})),
    'r25c_bulk_import': D((APPS + 'inventory/admin_bulk_import.py', 'bulk_import_view'), ('bulk_import',), _bulk_import,
                          lambda key, on: ('apply', 'preview') if on else (), modules=('bulk_import',)),
    'r25c_wallet_member': value_case(APPS + 'card_designs/switches.py', 'wallet_on', ('feature:membership.wallet_passes',),
                                     _wallet('member_card'), modules=('membership',)),
    'r25c_wallet_event': value_case(APPS + 'card_designs/switches.py', 'wallet_on', ('feature:events.wallet_passes',),
                                    _wallet('event_card'), modules=('events',)),
    'r25c_wallet_space': space_case(APPS + 'card_designs/wallet/views_credentials.py', '_wallet_space',
                                    ('events', 'feature:events.wallet_passes'), _wallet_space, modules=('events',),
                                    features=('events.wallet_passes',)),
    'r25c_guest_wallet': space_case(APPS + 'card_designs/wallet/views_guest.py', 'GuestPassWalletView.post',
                                    ('membership', 'feature:membership.guest_passes'), _guest_wallet,
                                    modules=('membership',), features=('membership.guest_passes',), seed=seed_member),
    'r25c_staff_issue': space_case(APPS + 'card_designs/staff_card_services.py', 'issue', ('membership',), _staff_issue,
                                   modules=('membership',), seed=made_staff_member),
    'r25c_auto_issue': value_case(APPS + 'card_designs/staff_card_hooks.py', 'after_roles_changed',
                                  ('feature:membership.staff_cards_auto_issue',), _auto_issue, modules=('membership',),
                                  features=('membership.staff_cards',), seed=made_staff_member),
}
