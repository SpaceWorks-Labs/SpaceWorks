# publicPages

Space, organization and personal pages: the page builder with templates and history, and the public page at a handle.

## Screens

Main components: `PublicHandlePage`, `CanonicalPageRedirect`, `ExtraSectionForms`, `FamilyProfileLink`,
`PageEditorAssets`, `PageHandleForm`, `PageImage`, `PagePresentationForm`, `PagePreview`, `PageRevisionHistory`,
`PageSectionForm`, `PageSectionsEditor`, `PageShare`, `PageTemplatePicker`. 10 smaller components sit beside them.

## Routes

- `/:handle`: `PublicHandlePage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `pageApi.ts`.
- Shared helpers: `publicV1Request`, `staffRequest`, `tenantPublicRequest`, `staffRequestBlob`,
`tenantPublicRequestBlob`.
- `queryKey` roots: `page-editor`, `page-handle`, `page-image`, `page-revisions`, `public-page`,
`public-page-collection`.

## Who can see it

The pages are public. The builder is for staff who manage the space or organization.
