# repairs

Reporting a problem with a machine, item or room, and the technician opt-in link.

## Screens

`TechnicianOptInPage`, `ReportProblem`.

## Routes

- `/technician-opt-in/:token`: `TechnicianOptInPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- Shared helpers: `memberRequest`, `publicV1Request`.
- `queryKey` roots: `member`, `technician-opt-in`.

## Who can see it

Members when issue reporting is on; the opt-in page works from its emailed link.
