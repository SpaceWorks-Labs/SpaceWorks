import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";
import { staffRequest, StructuredApiError } from "../../lib/api";
import { LostFoundDesk } from "./lostFound/LostFoundDesk";
import { NoticeDesk } from "./notices/NoticeDesk";
import { PauseDesk } from "./pause/PauseDesk";
import { MinorsDesk } from "./staff/MinorsDesk";
import { VolunteerCredits } from "./staff/VolunteerCredits";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

// screens-07 X4: the last row of page 2 was handled, so the server answers 404 for page 2.
it.each<[string, ReactNode]>([
  ["notices", <NoticeDesk makerspaceId={3} />], ["pauses", <PauseDesk makerspaceId={3} />],
  ["lost and found", <LostFoundDesk makerspaceId={3} />], ["minors", <MinorsDesk makerspaceId={3} canManageMakerspace={false} />],
  ["credits", <VolunteerCredits makerspaceId={3} />],
])("%s: a page that no longer exists goes back a page without an error", async (_name, desk) => {
  const pages: string[] = [];
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (path.includes("terms")) return [];
    const page = new URL(path, "https://x.test").searchParams.get("page") ?? "1";
    pages.push(page);
    if (page !== "1") throw new StructuredApiError(404, { code: "not_found", detail: "Invalid page." });
    return { count: 25, next: "https://x.test/?page=2", previous: null, results: [] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{desk}</QueryClientProvider>);
  const next = await screen.findByRole("button", { name: /next/i });
  await waitFor(() => expect(next).toBeEnabled());
  fireEvent.click(next);
  await waitFor(() => expect(pages).toContain("2"));
  await waitFor(() => expect(screen.getByRole("button", { name: /next/i })).toBeEnabled());
  expect(screen.queryByRole("alert")).toBeNull();
});
