from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.events.models import Event, EventRegistration
from apps.events.serializers_public import PUBLIC_EVENT_FIELDS, PublicEventSerializer
from apps.makerspaces.models import Makerspace
from tests.member_submission import active_member_client


pytestmark = pytest.mark.django_db

EXPECTED_FIELDS = {
    # Curated public website content only: the shared projection requires a released
    # page on a public, published, unexpired event and excludes draft children.
    'website',
    # Lane G explicitly adds public organization attribution, never membership proof.
    'participating_organizations', 'audience_label',
    # G-final: the organiser's chosen Space Works accent preset (a theme key).
    'accent_preset',
    # L1: how people attend (null while online events are off) and the noindex flag.
    'delivery_mode', 'indexable',
    # S13: deadlines render in the event's zone; #178: stage deadlines (detail only, [] elsewhere).
    'timezone_name', 'submission_stages',
    'public_token',
    'title',
    'description',
    'starts_at',
    'ends_at',
    'location',
    'location_kind',
    # External venue (0.12.0): the organiser's published address and map link for a public event.
    'venue_address', 'venue_map_url',
    'custom_form',
    'capacity',
    'show_registration_count', 'registration_count',
    'payment_amount',
    'currency',
    'availability',
    'registration_requires_approval',
    'effective_registration_cutoff_at',
    'registration_open',
    'image_url',
    'status',
    'organizers',
    # Recurrence grouping only: {public_token, title}. The series public_token is an
    # opaque public identifier -- deliberately NOT the sequential internal series id --
    # and no public route consumes it, so it grants nothing. The title is already public
    # via the occurrence itself.
    'series', 'registration_audience', 'category', 'tags', 'ticket_types',
    'ticket_selection_required', 'promo_codes_enabled',
}
FORBIDDEN_KEYS = {
    'id',
    # The resolved URL is public; the underlying object key is not part of the
    # contract and must never appear in the payload.
    'image_key',
    'pk',
    'makerspace',
    'makerspace_id',
    'created_by',
    'created_by_id',
    'created_at',
    'updated_at',
    'is_public',
    'registrations',
    'registration_counts',
    'confirmed_count',
    'occupancy',
    'remaining',
    'spots_left',
    'email',
    'phone',
    'name',
    'organizer',
    'waitlisted',
    'custom_answers',
}


def assert_no_public_leak(value, sentinels):
    if isinstance(value, dict):
        is_schema_question = set(value) == {
            'id', 'label', 'type', 'options', 'required',
        }
        is_catalogue_summary = set(value) in ({"id", "name"}, {"id", "name", "slug"}, {"id", "name", "amount", "audience", "spots_left"})
        for key, nested in value.items():
            if not is_schema_question and not is_catalogue_summary:
                assert key.lower() not in FORBIDDEN_KEYS
            assert_no_public_leak(nested, sentinels)
    elif isinstance(value, list):
        for nested in value:
            assert_no_public_leak(nested, sentinels)
    elif isinstance(value, str):
        lowered = value.lower()
        for sentinel in sentinels:
            assert sentinel.lower() not in lowered


def test_public_event_exact_allowlist_and_recursive_sentinel_leak_sweep():
    sentinels = {
        'sentinel-creator',
        'creator-sentinel@example.com',
        'Sentinel Registration Name',
        'registration-sentinel@example.com',
        '+919999999999',
        'Sentinel private answer',
    }
    creator = User.objects.create_user(
        username='sentinel-creator',
        email='creator-sentinel@example.com',
    )
    space = Makerspace.objects.create(name='Leak Space', slug='event-leak-space')
    start = timezone.now() + timedelta(days=1)
    event = Event.objects.create(
        makerspace=space,
        created_by=creator,
        title='Safe public workshop',
        description='<script>alert(1)</script>',
        starts_at=start,
        ends_at=start + timedelta(hours=2),
        location='Main hall',
        location_kind=Event.LocationKind.INDOOR,
        custom_form=[{
            'id': 'private_note',
            'label': 'Private note',
            'type': 'short_text',
            'options': [],
            'required': False,
        }],
        capacity=10,
        is_public=True,
        status=Event.Status.PUBLISHED,
    )
    EventRegistration.objects.create(
        event=event,
        name='Sentinel Registration Name',
        email='registration-sentinel@example.com',
        phone='+919999999999',
        custom_answers={
            'version': 1,
            'answers': [{
                'id': 'private_note',
                'label': 'Private note',
                'type': 'short_text',
                'value': 'Sentinel private answer',
            }],
        },
        status=EventRegistration.Status.WAITLISTED,
    )

    response = APIClient().get(
        reverse(
            'public-event-list',
            kwargs={'makerspace_slug': space.slug},
        )
    )

    assert response.status_code == 200
    assert len(response.data) == 1
    row = response.data[0]
    assert set(PUBLIC_EVENT_FIELDS) == EXPECTED_FIELDS
    assert set(PublicEventSerializer().fields) == EXPECTED_FIELDS
    assert set(row) == EXPECTED_FIELDS
    assert row['public_token'] == str(event.public_token)
    assert row['description'] == '<script>alert(1)</script>'
    assert row['location_kind'] == Event.LocationKind.INDOOR
    assert row['custom_form'] == event.custom_form
    assert row['availability'] in {'Available', 'Limited', 'Full'}
    assert_no_public_leak(response.data, sentinels)
    assert_no_public_leak(PublicEventSerializer(event).data, sentinels)

    _, member_client = active_member_client(
        space,
        'another-event-member',
        display_name='Another guest',
        email='another@example.com',
    )
    registration_response = member_client.post(
        reverse(
            'public-event-register',
            kwargs={
                'makerspace_slug': space.slug,
                'public_token': event.public_token,
            },
        ),
        {
            'custom_answers': {'private_note': 'Sentinel private answer'},
        },
        format='json',
    )
    assert registration_response.status_code == 201
    # The checkpoint-1 repair preserved the shipped status-only response.
    # The response also names the caller's OWN registration (registration_id, so the client can open its ticket;
    # PublicEventRegistrationResponseSerializer). It is the caller's own pk, never another person's data.
    assert set(registration_response.data) == {'status', 'registration_id'}
    assert_no_public_leak(registration_response.data, sentinels)


CLIENT_CREDENTIAL_SCHEMES = {'ServerHMAC', 'BrowserClient', 'PublishableKey'}


def _anonymous_with_client_credentials_only(operation):
    """Owner decision 496: a public route stays anonymous (`{}` present) and may offer ONLY the API-client
    credential schemes the schema adds on HMAC-protected prefixes, never a user sign-in scheme
    (jwtAuth, personalAccessToken, oauth2). Same shape as test_public_routes_offer_client_credentials."""
    security = operation.get('security', [])
    offered = {scheme for requirement in security for scheme in requirement}
    return {} in security and offered <= CLIENT_CREDENTIAL_SCHEMES


def test_openapi_has_exact_public_contracts_and_documented_errors():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    components = schema['components']['schemas']
    event_schema = components['PublicEvent']
    input_schema = components['PublicEventRegistrationInput']
    response_schema = components['PublicEventRegistrationResponse']

    assert set(event_schema['properties']) == set(PUBLIC_EVENT_FIELDS)
    availability_ref = event_schema['properties']['availability']['allOf'][0][
        '$ref'
    ]
    availability_schema = components[availability_ref.rsplit('/', 1)[-1]]
    assert availability_schema['enum'] == [
        'Available',
        'Limited',
        'Full',
    ]
    assert {'id', 'pk', 'makerspace', 'created_by'} & set(
        event_schema['properties']
    ) == set()
    assert set(input_schema['properties']) == {
        'custom_answers', 'phone', 'email', 'invite_code', 'ticket_type_id', 'promo_code',
        'host_waiver_id', 'host_waiver_version', 'host_waiver_accepted',
        # G-final prepared (schema v2) form input; all write-only.
        'answers', 'form', 'operation_id', 'derivations', 'save_choices',
        'saved_detail_versions', 'event_date_revision',
        # Inline stage forms and the reimbursement request ride the same submit; also write-only.
        'stage_forms', 'reimbursement_request',
    }
    assert input_schema.get('required', []) == []
    assert all(
        field['writeOnly'] for field in input_schema['properties'].values()
    )
    # `save_intent` is the member's own saved-details intent, present only for v2 forms; `already_registered`
    # tells the caller that their own first answers were kept.
    assert set(response_schema['properties']) == {'status', 'save_intent', 'registration_id', 'already_registered'}
    status_property = response_schema['properties']['status']
    status_ref = status_property.get('$ref') or status_property['allOf'][0]['$ref']
    assert 'pending_approval' in components[status_ref.rsplit('/', 1)[-1]]['enum']

    list_operation = schema['paths'][
        '/api/v1/public/{makerspace_slug}/events/'
    ]['get']
    register_operation = schema['paths'][
        '/api/v1/public/{makerspace_slug}/events/{public_token}/register/'
    ]['post']
    assert _anonymous_with_client_credentials_only(list_operation)
    assert register_operation.get('security')
    assert {'201', '400', '401', '403', '404', '409', '429'} <= set(
        register_operation['responses']
    )
    assert register_operation['responses']['201']['content'][
        'application/json'
    ]['schema']['$ref'].endswith('/PublicEventRegistrationResponse')
    assert register_operation['responses']['409']['content'][
        'application/json'
    ]['schema']['$ref'].endswith('/HardwareRequestError')
    for code in ('400', '429'):
        error_schema = register_operation['responses'][code]['content'][
            'application/json'
        ]['schema']
        assert error_schema == {'type': 'object', 'additionalProperties': {}}
    # The 404 is typed: it carries the one code for a promo or invitation code that cannot be used.
    assert register_operation['responses']['404']['content'][
        'application/json'
    ]['schema']['$ref'].endswith('/HardwareRequestError')
    assert '409' not in list_operation['responses']

    detail_operation = schema['paths'][
        '/api/v1/public/{makerspace_slug}/events/{public_token}/'
    ]['get']
    assert _anonymous_with_client_credentials_only(detail_operation)
    assert {'200', '400', '404', '429'} <= set(detail_operation['responses'])
    assert detail_operation['responses']['200']['content']['application/json']['schema'][
        '$ref'
    ].endswith('/PublicEvent')
    assert set(components['EventEligibleMember']['properties']) == {'member_id', 'display_name'}
    for path in (
        '/api/v1/admin/events/{id}/invites/',
        '/api/v1/admin/events/{id}/ticket-types/',
        '/api/v1/admin/events/{id}/promo-codes/',
        '/api/v1/admin/makerspaces/{makerspace_id}/event-categories/',
    ):
        # DRF spectacular normalizes a detail pk to id in the generated contract.
        for method, success in (('get', '200'), ('post', '201')):
            operation = schema['paths'][path][method]
            assert operation.get('security')
            assert {success, '400', '401', '403', '404'} <= set(operation['responses'])
        assert any(parameter['name'] == 'page' for parameter in schema['paths'][path]['get']['parameters'])
