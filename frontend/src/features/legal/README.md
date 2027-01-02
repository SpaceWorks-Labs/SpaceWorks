# legal

Privacy and terms pages, and their editor.

## Screens

`LegalPage`, `LegalLinks`, `LegalMarkdown`, `LegalPagesEditor`.

## Routes

- `/privacy`: `LegalPage`
- `/terms`: `LegalPage`
- `/imprint`: `LegalPage`

## API and query keys

- API modules: `legalApi.ts`.
- Shared helpers: `staffRequest`.
- `queryKey` roots: `legal-page`.
- Invalidates: `legal-page`.

## Who can see it

The pages are public. The editor is a staff setting.
