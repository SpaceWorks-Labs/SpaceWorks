# public

The home page of a space: header, opening hours, areas, notices and featured activities.

## Screens

`FamilyHome`, `SingleTenantHome`, `MakerspacePage`, `ClosedNoticeBanner`, `FeaturedActivities`, `MakerspaceAreas`,
`MakerspaceHeader`, `MakerspaceSection`, `OpenNowIndicator`, `OpeningHoursDetails`.

## Routes

- `/`: `FamilyHome`
- `/m/:slug`: `FamilyHome`, `SingleTenantHome`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- Shared helpers: `tenantPublicRequest`.
- `queryKey` roots: `public-events`.

## Who can see it

Public.
