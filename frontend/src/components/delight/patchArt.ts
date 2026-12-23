/**
 * Patch's art map: the one place that names a Patch file (docs/brand/README.md, "Patch, the mascot").
 * Every file is copied unchanged from the design system's mascot kit (SpaceWorks-Design `mascot/`);
 * never recolour, filter, flip or re-encode them. Screens use the Patch components, never these paths.
 */
const pair = (light: string, dark: string) => ({ light: `/brand/patch/${light}`, dark: `/brand/patch/${dark}` });

export const PATCH = {
  // Walk sheets: eight 256x176 frames side by side, built from mascot/walk*/ (light) and
  // mascot/dark/walk*/ (the dark theme's sticker border). Frame 6 (index 5) has the eyes closed.
  walkRight: pair("patch-walk-right.webp", "patch-walk-right-dark.webp"),
  walkLeft: pair("patch-walk-left.webp", "patch-walk-left-dark.webp"),
  // Hero still, 272x272: frame 1 (idle) of the hero loop. Light is mascot/original/frames/patch-01-idle.webp
  // (lossless, pixel-identical to the kit's PNG), dark is mascot/dark/compressed/frames/patch-01-idle.webp.
  hero: pair("patch-idle.webp", "patch-idle-dark.webp"),
} as const;

/** The walk cycle: eight frames of 120 ms (0.96 s a loop); frame 6 (index 5) doubles as the nap. */
export const PATCH_WALK = { frames: 8, frameMs: 120, napFrame: 5 } as const;
/** The hero files' own size in px: Patch is never drawn larger than this. */
export const PATCH_HERO_PX = 272;
/** Full-page loads shorter than this keep the box loader, so fast loads never flash Patch. */
export const PATCH_WALK_DELAY_MS = 1000;
