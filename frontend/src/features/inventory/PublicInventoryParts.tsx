import { t } from "@lingui/core/macro";
import type { PublicCategory } from "../../types/inventory";

export type View =
  | { kind: "all" }
  | { kind: "sort"; sort: "popular" | "most_used" }
  | { kind: "category"; slug: string };

export function formatSlug(slug: string): string {
  return slug
    .split("-")
    .filter(Boolean)
    .map((part) => `${part.charAt(0).toUpperCase()}${part.slice(1)}`)
    .join(" ");
}

export function CatalogSidebar({ categories, view, onSelect }: { categories: PublicCategory[]; view: View; onSelect: (view: View) => void }) {
  type Choice = { label: string; value: View; active: boolean; count?: number };
  const browse: Choice[] = [
    { label: t`All items`, value: { kind: "all" }, active: view.kind === "all" },
    { label: t`Popular`, value: { kind: "sort", sort: "popular" }, active: view.kind === "sort" && view.sort === "popular" },
    { label: t`Most used`, value: { kind: "sort", sort: "most_used" }, active: view.kind === "sort" && view.sort === "most_used" },
  ];
  const byCategory: Choice[] = categories.map(category => ({ label: category.name, value: { kind: "category" as const, slug: category.slug }, active: view.kind === "category" && view.slug === category.slug, count: category.product_count }));
  const chip = (choice: Choice) => <button key={choice.value.kind === "category" ? `category:${choice.value.slug}` : choice.value.kind === "sort" ? choice.value.sort : "all"} className={choice.active ? "desk-button-brand" : "desk-button"} aria-current={choice.active ? "page" : undefined} onClick={() => onSelect(choice.value)} type="button">
    {choice.label}{choice.count != null ? <span className="ml-2 tabular-nums">({choice.count})</span> : null}
  </button>;
  // Chips wrap instead of scrolling sideways, so every category and its count stays in view.
  return <nav aria-label={t`Catalog browse`} className="grid gap-3">
    <div className="flex flex-wrap gap-2">{browse.map(chip)}</div>
    {byCategory.length ? <div className="grid gap-2"><h2 className="text-sm text-muted">{t`Categories`}</h2><div className="flex flex-wrap gap-2">{byCategory.map(chip)}</div></div> : null}
  </nav>;
}
