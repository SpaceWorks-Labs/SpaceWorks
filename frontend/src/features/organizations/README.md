# organizations

The public organization directory and page, invitations, and the organization workspace with plans and ID programmes.

## Screens

Main components: `JoinPage`, `OrganizationInvitationRedeemPage`, `PublicOrganizationPage`,
`PublicOrganizationDirectory`, `ProgrammePage`, `OrganizationMemberRollup`, `OrganizationPlans`,
`OrganizationReviewDrawer`, `OrganizationReviewQueue`, `OrganizationReviewStatus`, `OrganizationSelfCreation`,
`ProgrammeImport`, `ProgrammeMembers`, `ProgrammeSettings`. 3 smaller components sit beside them.

## Routes

- `/o/:organizationSlug`: `PublicOrganizationPage`
- `/o/:organizationSlug/ids/:programmeSlug`: `JoinPage`
- `/organization-invitations/redeem/:token`: `OrganizationInvitationRedeemPage`
- `/organizations`: `PublicOrganizationDirectory`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `idProgrammes/api.ts`, `organizationSelfServiceApi.ts`, `publicDirectoryApi.ts`,
`publicOrganizationsApi.ts`, `review/reviewApi.ts`.
- Shared helpers: `staffRequest`, `publicV1Request`, `getAccessToken`, `refreshAccessToken`, `staffRequestBlob`,
`memberRequest`.
- `queryKey` roots: `id-programmes`, `id-programme-cards`, `organizations`, `card-design`, `id-programme-design`,
`id-programme-join`, `public-organization`, `public-organization-directory`, `staff`.
- Invalidates: `id-programmes`, `id-programme-cards`, `card-design`, `staff`.

## Who can see it

The directory and pages are public. The workspace needs an organization role.
