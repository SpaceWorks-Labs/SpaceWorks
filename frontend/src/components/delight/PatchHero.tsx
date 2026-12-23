import { PATCH, PATCH_HERO_PX } from "./patchArt";
import { usePatchAllowed, usePatchTheme } from "./usePatch";

/**
 * Patch's hero still for onboarding and full error pages: the layout's one bold moment. Decorative
 * (empty alt inside an aria-hidden block) beside the page's real text, and still by nature, so reduced
 * motion changes nothing. Only the current theme's file is set, loaded lazily at the moment of use.
 * Clear space is a quarter of its height on every side. Never place it beside the box symbol.
 */
export function PatchHero({ size = 136 }: { size?: number }) {
  const allowed = usePatchAllowed();
  const theme = usePatchTheme();
  if (!allowed) return null;
  const px = Math.min(size, PATCH_HERO_PX);
  return <div aria-hidden="true" data-patch="hero" className="pointer-events-none flex justify-center" style={{ padding: px / 4 }}>
    <img alt="" src={PATCH.hero[theme]} width={px} height={px} loading="lazy" decoding="async" draggable={false} />
  </div>;
}
