# Documentation browser

## Route(s)

- `/docs/*`

**Audience** Anonymous. The browser resolves its own document slug.

## What the page does

Browse repository guides and the API reference. Markdown, diagrams and the API view load through the documentation shell.

## What changed for 1.0.0 and why

- The in-app docs were updated in the production gap pass (FP2-C). `0cc94055a`

## Backend it talks to

Bundled documentation content and the schema loaded by the API reference component.

## Source

- [frontend/src/features/docs/DocsPage.tsx](../../frontend/src/features/docs/DocsPage.tsx)
