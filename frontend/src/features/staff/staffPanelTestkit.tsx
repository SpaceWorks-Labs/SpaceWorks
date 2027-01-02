import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";

import { StructuredApiError } from "../../lib/api";

/** A GET that answers 500, and one that never answers: the two ways a list is "not known yet" (screens-01a). */
export const serverError = () => new StructuredApiError(500, { code: "server_error" });
export const unreadGets: [string, () => Promise<never>][] = [
  ["failed", () => Promise.reject(serverError())],
  ["still loading", () => new Promise<never>(() => {})],
];

/** Renders one staff panel with a fresh query cache and no retries. */
export function renderStaffPanel(ui: ReactElement, entry = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const wrap = (node: ReactElement) => <QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}>{node}</MemoryRouter></QueryClientProvider>;
  const view = render(wrap(ui));
  return { ...view, client, rerenderPanel: (node: ReactElement) => view.rerender(wrap(node)) };
}
