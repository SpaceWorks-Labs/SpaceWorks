# Space settings

## Route(s)

- `/admin/settings`
- `/m/:slug/admin/settings`
- `/admin/settings/:section`
- `/m/:slug/admin/settings/:section`

**Audience** Staff. `manage_makerspace` opens the tab. Section and write permissions are checked separately. See the [console path rules](README.md#staff-console).

## What the page does

Edit settings for physical space, enabled areas and relevant policy. Use the routed sections to open a settings group directly. Fields show validation, pending, failed and successful saves. The space’s public page editor and Public stats settings are available through their sections when eligible.

## What changed for 1.0.0 and why

- Settings workflows were completed so staff can reach individual configuration actions. `6773f90cf`
- Settings writes now report field errors and retryable failures in their section so staff can correct and retry the right save (G8). `c5071e2f6`
- Public page editing gained templates and published sections, and Public stats gained ordering and a TV setting so staff can control what visitors and screens see. `0d7b19b79`, `e72f2d560`

## Backend it talks to

Space configuration at `/admin/makerspaces/:id`, archive requests at `/admin/makerspace/:id/archive-requests`, and section-specific setting APIs. Key `['staff', 'archive-requests', id]` for archive requests.

## Source

- [frontend/src/features/staff/MakerspaceSettingsPanel.tsx](../../frontend/src/features/staff/MakerspaceSettingsPanel.tsx)
