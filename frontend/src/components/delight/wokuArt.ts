/**
 * Woku's art map: the one place that names a Woku file (docs/brand/README.md, "Woku, the mascot").
 * Every file is copied unchanged from the design system's mascot kit (SpaceWorks-Design-System
 * `mascot/`; the poses are its 512 px renditions in `site/public/thumbs/mascot/poses/`); never
 * recolour, filter, flip or re-encode them. Screens use the Woku components, never these paths.
 */
const pair = (name: string) => ({ light: `/brand/woku/${name}.webp`, dark: `/brand/woku/${name}-dark.webp` });

export const WOKU = {
  // Walk sheets: eight 256x176 frames side by side, from mascot/walk/ (light) and mascot/dark/walk/
  // (the dark theme's sticker border). Frame 6 (index 5) has the eyes closed.
  walkRight: pair("woku-walk-right"),
  walkLeft: pair("woku-walk-left"),
} as const;

/** The still poses, each named after the one moment it is for (mascot/README.md). */
export const WOKU_POSES = {
  "welcome": pair("welcome"), // sign-up and onboarding
  "lost-page": pair("lost-page"), // not found, and "nothing matches"
  "something-broke": pair("something-broke"), // an error that is our fault
  "nothing-here": pair("nothing-here"), // a real empty state
  "no-access": pair("no-access"), // a role or an induction is needed first
  "your-tool": pair("your-tool"), // a loan ready to collect
  "overdue": pair("overdue"), // an overdue loan, to the borrower only
  "thinking": pair("thinking"), // a long wait, when motion is reduced
} as const;
export type WokuPoseName = keyof typeof WOKU_POSES;

/** The walk cycle: eight frames of 120 ms (0.96 s a loop); frame 6 (index 5) doubles as the nap. */
export const WOKU_WALK = { frames: 8, frameMs: 120, napFrame: 5 } as const;
/** The pose files' own size in px: Woku is never drawn larger than this. */
export const WOKU_POSE_PX = 512;
/** Full-page loads shorter than this keep the box loader, so fast loads never flash Woku. */
export const WOKU_WALK_DELAY_MS = 1000;
