# organizations

## Owns

Organizations that own or link several spaces: profile and public page, members, invitations, review, and the
authority an organization role gives over its spaces.

Entry points for other apps: the governance and membership services.

## Main models

`Organization`, `OrganizationPublicPage`, `OrganizationPublicPageRevision`, `OrganizationPublicPageAsset`,
`OrganizationInvitation`, `OrganizationLeaveReceipt`, `OrganizationMakerspace`, `OrganizationMembership`,
`OrganizationPublicPageRevisionAsset`, `OrganizationPublicPageRevisionMember`, `OrganizationPublicPageStorage`,
`OrganizationReview`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/admin/organizations/{pk}/makerspaces` | 2 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/organizations/{pk}/memberships` | 2 | no staff action named in the view |
| `/api/v1/admin/organization-invitations/{pk}` | 1 | no staff action named in the view |
| `/api/v1/admin/organization-reviews` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations/{pk}` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations/{pk}/invitations` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations/{pk}/member-rollup` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations/{pk}/resubmit` | 1 | no staff action named in the view |
| `/api/v1/admin/organizations/{pk}/review` | 1 | no staff action named in the view |
| `/api/v1/auth/organization-invitations` | 1 | no staff action named in the view |
| `/api/v1/auth/organizations` | 1 | no staff action named in the view |

6 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A route without a staff action is public, belongs to the signed-in person, is superadmin-only, or checks
its authority deeper in a service: read the view.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives model save and delete signals.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `ORGANIZATION_INVITATION_ALLOW_ANY_RECIPIENT`, `ORGANIZATION_PUBLIC_DIRECTORY_ENABLED`,
`ORGANIZATION_REVIEW_REQUIRED`, `ORGANIZATION_SELF_CREATION_ENABLED`, `ORGANIZATION_SELF_CREATION_MAX_OWNED`,
`ORGANIZATION_SELF_CREATION_MAX_PER_DAY`, `PUBLIC_APP_BASE_URL`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `DEFAULT_EXPIRY_DAYS` (7), `MAX_EXPIRY_DAYS` (30), `EVENT_LIMIT` (12), `SLUG_HOLD_DAYS` (30).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `core`, `events`, `hardware_requests`, `integrations`,
`inventory`, `makerspaces`, `managed_hosting`, `separability`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `bookings`, `card_designs`, `event_reimbursements`, `events`, `groupings`,
`hosting_requests`, `id_programmes`, `integrations`, `makerspaces`, `managed_hosting`, `operations`, `payments`,
`space_controls`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (organisation accounts own spaces and programmes).

## Tests

`backend/tests/organizations/`.

Run them with `./scripts/dev.sh test --area organizations`.
