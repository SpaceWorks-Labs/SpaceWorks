import { useSearchParams } from "react-router-dom";
import type { SetStateAction } from "react";

export type ListState = Record<string, string>;
/** Text typed letter by letter: `q`, `search`, or a prefixed one such as `requestQ`. */
const isTyped = (key: string) => key === "q" || key === "search" || key.endsWith("Q");
const isPage = (key: string) => key === "page" || key.endsWith("Page");

export function readListState<T extends ListState>(params: URLSearchParams, defaults: T): T {
  return Object.fromEntries(Object.entries(defaults).map(([key, fallback]) => {
    const raw = params.get(key) ?? fallback;
    const value = isPage(key) ? (/^[1-9]\d{0,5}$/.test(raw) ? raw : fallback) : raw;
    return [key, value];
  })) as T;
}

/** URL is the source of truth. Router navigation restores state on Back/Forward. */
export function useUrlListState<T extends ListState>(initialDefaults: T, prefix = "") {
  const defaults = { columns: "", density: "comfortable", ...initialDefaults };
  const [params, setParams] = useSearchParams();
  const localParams = (source: URLSearchParams) => new URLSearchParams(Object.keys(defaults).flatMap((key) => source.has(prefix + key) ? [[key, source.get(prefix + key)!]] : []));
  const values = readListState(localParams(params), defaults);
  // screens-02a X1: every letter replaces the current history entry, so Back leaves the list in one step.
  // A tab, filter or page is a choice and adds an entry.
  const update = (patch: ListState, resetPages = true, replace = Object.keys(patch).length > 0 && Object.keys(patch).every(isTyped)) => {
    setParams((current) => {
      const next = new URLSearchParams(current);
      const state: ListState = { ...readListState(localParams(current), defaults), ...patch };
      if (resetPages) Object.keys(defaults).filter(isPage).forEach((key) => { state[key] = defaults[key]; });
      Object.keys(defaults).forEach((key) => {
        if (state[key] === defaults[key] || !state[key]) next.delete(prefix + key);
        else next.set(prefix + key, state[key]);
      });
      return next;
    }, { replace });
  };
  const setFilter = (key: string, value: string) => update({ [key]: value });
  const setPage = (page: SetStateAction<number>, key: string = "page") => {
    const current = Number(values[key] ?? 1);
    const next = typeof page === "function" ? page(current) : page;
    update({ [key]: String(Math.max(1, next)) }, false);
  };
  /** Correct the page without a history entry (a page that no longer exists). */
  const replacePage = (page: number, key: string = "page") => update({ [key]: String(Math.max(1, page)) }, false, true);
  const restore = (state: ListState) => update({ ...defaults, ...Object.fromEntries(Object.entries(state).filter(([key]) => key in defaults)) }, false);
  // Presentation belongs in the URL and SavedView, not API filtering.
  const query = new URLSearchParams(Object.entries(values).filter(([key]) => key !== "columns" && key !== "density")).toString();
  return { values, page: Number(values.page ?? 1), setPage, replacePage, setFilter, update, restore, query };
}

export type UrlListState = { values: ListState; setFilter: (key: string, value: string) => void; restore: (state: ListState) => void };
