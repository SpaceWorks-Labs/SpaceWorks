// The space brand kit as the designer sees it (CARD-STUDIO-CANVA interface note 5). `GET /admin/card-designs/{id}/brand-kit`
// returns the first three keys today; lane L4's server work adds the rest, all optional so an older server still parses.
// Lane L3 reads `heading_font` / `body_font` (text presets); lane L4 fills them.

import type { CardBrandKit } from "../../generated/api";
export type { CardLogoColour as LogoColour } from "../../generated/api";

export type BrandKit = Pick<CardBrandKit, "colours" | "logos" | "fonts"> &
  Partial<Omit<CardBrandKit, "colours" | "logos" | "fonts">>;
