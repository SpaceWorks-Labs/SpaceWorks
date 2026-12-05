import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, type Mock } from "vitest";

import { apiError } from "../../../lib/api/errors";

/** UX-B: the message for a key the form does not show; it must land in the form's alert. */
export const UNKNOWN = "The server refused a value this form does not show.";

/** Every GET answers `reads(path)`; every write is refused with this 400 validation body. */
export function serveRefusal(request: Mock, body: Record<string, unknown>, reads: (path: string) => unknown = () => []) {
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if ((init?.method ?? "GET") === "GET") return reads(path);
    throw apiError(400, body);
  });
}

export function mount(node: ReactNode) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    {node}</QueryClientProvider>);
}

/** The known message sits on its control (once), the typed value is kept, and the unknown one is in the form's alert only. */
export async function expectPlaced(control: HTMLElement, message: string, value: string | number) {
  await waitFor(() => expect(control).toHaveAttribute("aria-invalid", "true"));
  expect(control).toHaveAccessibleDescription(expect.stringContaining(message));
  expect(screen.getByText(message)).toBeVisible();
  expect(control).toHaveValue(value);
  const alert = screen.getAllByRole("alert").find(node => node.textContent?.includes(UNKNOWN));
  expect(alert).toBeDefined();
  expect(alert).not.toHaveTextContent(message);
}
