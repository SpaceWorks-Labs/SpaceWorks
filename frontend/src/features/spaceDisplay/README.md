# spaceDisplay

The TV screen a space pairs with, its panels, and the staff settings for screens and Anthias players.

## Screens

Main components: `SpaceDisplayPage`, `AnthiasSettings`, `DisplayCanvas`, `DisplayConfigFields`, `DisplayPreview`,
`DisplayRow`, `DisplaysSettings`, `EventsCalendarSection`, `HereNowSection`, `MachinesNowSection`, `PanelOrderEditor`,
`PersonCard`, `PublicPageSettings`, `ScreenLinkBlock`. 2 smaller components sit beside them.

## Routes

- `/display`: `SpaceDisplayPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `anthiasApi.ts`, `api.ts`.
- Shared helpers: `staffRequest`, `tenantPublicRequest`.
- `queryKey` roots: `presence`, `space-display`, `space-now`.
- Invalidates: `space-now`.

## Who can see it

The paired screen itself; settings are for staff who manage the space.
