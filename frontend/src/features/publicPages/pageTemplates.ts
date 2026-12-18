import { t } from "@lingui/core/macro";
import { newSection } from "./documentDefaults";
import type { PageDocument, SectionType } from "./pageTypes";

export type PageTemplate = { key: string; label: string; description: string; types: SectionType[] };

/** Starting layouts: each is only an ordered set of sections the owner can then edit. */
export const pageTemplates = (): PageTemplate[] => [
  { key: "welcome", label: t`Welcome`, description: t`A hero, your story, live counts and upcoming events.`,
    types: ["hero", "about", "live_counts", "upcoming_events", "location"] },
  { key: "showcase", label: t`Showcase`, description: t`Hero, image and text, gallery, card designs and a video.`,
    types: ["hero", "image_text", "gallery", "card_showcase", "video"] },
  { key: "community", label: t`Community`, description: t`Your story, a timeline, the committee and testimonials.`,
    types: ["about", "timeline", "team", "testimonials", "links"] },
  { key: "resources", label: t`Resources`, description: t`A short intro with downloads and useful links.`,
    types: ["about", "downloads", "links", "location"] },
];

/**
 * Adds the template's sections that the owner may use and that are not already on the page, keeping every
 * existing section (and its content) in place. Never exceeds the section limit.
 */
export function applyTemplate(document: PageDocument, template: PageTemplate, allowed: SectionType[], max = 20): PageDocument {
  const present = new Set(document.sections.map(section => section.type));
  const added = template.types.filter(type => allowed.includes(type) && !present.has(type));
  const room = Math.max(0, Math.min(20, max) - document.sections.length);
  return { ...document, sections: [...document.sections, ...added.slice(0, room).map(type => newSection(type))] };
}
