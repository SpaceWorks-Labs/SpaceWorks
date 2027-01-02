import { t } from "@lingui/core/macro";
import type { FieldKey, SavedValue } from "./types";

/** Presentation labels only; F's server registry remains the validation authority. */
export const fields: { key: FieldKey; label: string; sensitive?: boolean; type?: "date" | "url" | "tel"; multiline?: boolean }[] = [
  { key: "name", get label() { return t`Name`; } }, { key: "phone", get label() { return t`Contact phone`; }, type: "tel" },
  { key: "institution", get label() { return t`School or college`; } }, { key: "organization", get label() { return t`Organisation`; } },
  { key: "study_level", get label() { return t`Level of study`; } }, { key: "country", get label() { return t`Country code`; } },
  { key: "skills", get label() { return t`Skills (separated by commas)`; } }, { key: "github_url", get label() { return t`GitHub`; }, type: "url" },
  { key: "linkedin_url", get label() { return t`LinkedIn`; }, type: "url" }, { key: "portfolio_url", get label() { return t`Portfolio`; }, type: "url" },
  { key: "shirt_size", get label() { return t`T-shirt size`; } }, { key: "date_of_birth", get label() { return t`Date of birth`; }, type: "date", sensitive: true },
  { key: "dietary_needs", get label() { return t`Dietary needs`; }, multiline: true, sensitive: true },
  { key: "accessibility_needs", get label() { return t`Accessibility needs`; }, multiline: true, sensitive: true },
  { key: "emergency_contact", get label() { return t`Emergency contact`; }, sensitive: true },
];
export function textValue(value: SavedValue | null | undefined) { return Array.isArray(value) ? value.join(", ") : typeof value === "string" ? value : ""; }
export function typedValue(key: FieldKey, text: string): SavedValue { return key === "skills" ? text.split(",").map(s => s.trim()).filter(Boolean) : text; }
