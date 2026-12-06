// The space brand kit as the designer sees it (CARD-STUDIO-CANVA interface note 5). `GET /admin/card-designs/{id}/brand-kit`
// returns the first three keys today; lane L4's server work adds the rest, all optional so an older server still parses.
// Lane L3 reads `heading_font` / `body_font` (text presets); lane L4 fills them.

export type BrandKit = {
  colours: { label: string; hex: string }[];
  logos: { source: string; label: string }[];
  fonts: string[];
  /** A font family from the card font library, chosen by the space for headings and body text. */
  heading_font?: string;
  body_font?: string;
  /** Colours drawn from the space logo, with their contrast against white and dark text (WCAG AA = 4.5:1). */
  logo_colours?: LogoColour[];
  /** At most 12 #RRGGBB colours the space saved. */
  saved_colours?: string[];
  makerspace_id?: number; makerspace_name?: string; logo_url?: string | null; revision?: number;
};

export type LogoColour = { hex: string; ratio_on_white: number; ratio_on_dark: number; aa_text_on_white: boolean;
  aa_text_on_dark: boolean };
