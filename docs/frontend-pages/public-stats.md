# Public statistics and TV board

## Route(s)

- `/stats`
- `/m/:slug/stats`
- `/stats/tv`
- `/m/:slug/stats/tv`

**Audience** Anonymous where published. The public statistics API determines whether the space publishes these figures.

## What the page does

Read published aggregate statistics. The TV route renders them for a shared display. Empty or unavailable data and request errors have distinct views.

## What changed for 1.0.0 and why

- Statistics gained ordering and a dedicated TV mode so a space can present the same figures on a shared screen (#170). `e72f2d560`
- The stats and TV pages gained explicit titles so viewers can identify the display. `aca724c1d`

## Backend it talks to

GET `/public/:slug/stats/`. Both presentations use `publicStatsKey(slug)`.

## Source

- [frontend/src/features/stats/PublicStatsPage.tsx](../../frontend/src/features/stats/PublicStatsPage.tsx)
- [frontend/src/features/stats/PublicStatsTvPage.tsx](../../frontend/src/features/stats/PublicStatsTvPage.tsx)
