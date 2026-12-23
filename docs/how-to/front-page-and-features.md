---
title: The SpaceWorks front page and the Features page
group: How-to guides
order: 220
summary: What the product page at your site's front page shows, how the Features page is built, and how to switch the front page on or off.
---

# The SpaceWorks front page and the Features page

The **product landing page** is at `/about` while the landing switch is on. The front page (`/`) shows it when there are no public spaces or the backend is unreachable; one public space opens that space, and several open the directory. The Features page (`/features`) lists every module, and the Docs page (`/docs`) serves the product documentation on the same domain (`<domain>/docs`). The README links to these product pages for the full catalogue; `docs/MODULES.md` remains the developer reference.

## What visitors see

The front page is a single scrolling story, written in the app's own look in light and dark themes:

- **An opening scene** that stays in place while you scroll: the tagline lifts away, a preview of the staff console rises into view and the page moves on to the overview.
- **A sample loan told step by step**, next to a record that stays pinned and fills in as each step passes.
- **The areas** (inventory, machines, events, bookings, memberships, payments, the shop and more), **how it works**, **self-hosting**, **the open-source licence**, **the apps**, **the docs** and **common questions**. Each section fades in once as it arrives.
- **Every module**, generated from the shared module catalogue, with what it adds, its default and what happens without it. The same sections as Features explain integrations, how modules connect, free and paid operation, limits and public TV setup. The spaces directory stays one click away in the navigation.
- A faint tiled pattern of the SpaceWorks symbol behind the opening and overview sections, kept low-contrast so text stays easy to read, and the mascot Patch as one decorative moment on some pages.

The scrolling effect is turned off, and the page reads as an ordinary static page, when the visitor prefers reduced motion or the screen is narrower than a tablet. Every section is still there and in the same order.

### Where the links go

The page links to three public repositories:

| Link | Where it points |
| --- | --- |
| Main project | `github.com/SpaceWorks-Labs/SpaceWorks` |
| Android app | `github.com/SpaceWorks-Labs/SpaceWorks-Android` |
| iOS app | `github.com/SpaceWorks-Labs/SpaceWorks-iOS` |

The apps section has a row for the native Android and iOS apps, each with a "Download from GitHub Releases" link (no app-store listings). Both apps are still in development, so those links lead to a "not found" page until the first release is published; the source repositories are linked from the open-source section and the footer. Everything also works in the browser, and members can add their member area to the home screen.

## The Features page

The Features page (`/features`) groups every module like the module settings screen. Each card links to `/features/<module>` with:

- what the module adds, whether it is always on or optional, and what happens without it;
- its feature switches from the existing feature definitions, including ID cards and wallet passes;
- reports, analytics, limits, integrations and the matching in-app module guide.

The landing page and Features also carry the shared catalogue details:

- **Connections:** membership and mobile require member accounts; reimbursements require events. Optional links join event loans, machine jobs, bookings, included membership hours, event pickups and presence. Disabled links leave other areas working.
- **Integrations:** native apps, signed devices, email and chat, social/OIDC/phone sign-in, payment providers, calendars, scoped API clients and S3-compatible storage.
- **Free and paid:** every area can run free. Area charge switches record debts in the permanent ledger; online checkout is optional. Shop catalogue and stock work free, but selling requires its charge switch. Offline receipts and existing debts survive switching charging off.
- **Limits:** resource quotas are unlimited until the superadmin sets them; fixed upload, validation and security bounds still apply. Existing workflows and settlement remain available, while handovers still require room for evidence.
- **Public TV:** enable Presence and Space display screens, pair at `/display` using its six-character code within 30 minutes or create an address, then preview sections, layout, theme, name privacy and refresh interval. An address is shown once and can be replaced. Source modules control which sections appear.

Module names, feature switches and report/limit lists reuse the app's definitions. Curated explanations cover cross-module behavior and what turning a module off hides. Turning modules off keeps their data; deleting rows is a separate superadmin action.

Features, Docs and Spaces work whether the landing switch is on or off. `/about` redirects to `/` when it is off.

## Switch the front page on or off

The front page is **on by default on every install**, self-hosted ones included. A space that wants its own home page at `/` can switch it off.

- **At install.** Setup asks "Show the SpaceWorks product page at your site's front page?" The default is yes, and quick setup keeps it on. See [Install and update](../install-and-update.md).
- **Later.** On the server, run `bash scripts/apply-settings.sh --landing off` (or `--landing on`). This changes the `HUB_LANDING_ENABLED` setting and applies it without touching your data. See the [environment reference](../environment-reference.md).

### What `/` shows when the front page is off

| Public spaces on this server | What `/` shows |
| --- | --- |
| Exactly one | That space's home page, the same page as `/m/<slug>` |
| Several, or none | The spaces directory (`/spaces`) |

A space on its own domain never showed the product page, so nothing changes for it.

## Check it worked

1. Open your site's front page in a private window.
2. With the switch on, an empty or unreachable public directory shows the product story. One public space opens its home; several open the directory. With the switch off, an empty directory stays a directory too.
3. Open `/features`, `/docs` and `/spaces`. All three should load either way.

## See also

- [Install and update](../install-and-update.md)
- [Hosting environment settings](../hosting/environment.md)
- [Areas and modules overview](../modules/index.md)
