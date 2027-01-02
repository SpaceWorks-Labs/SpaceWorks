/** line-web-04a P1-F6: checking out the only person on page 2 returns to page 1 instead of a missing page. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PresenceRoster } from "./PresenceRoster";

const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest: api.staffRequest }));

const person = (id: number, name: string) => ({ account_id: id, display_name: name, role_label: "Member", status: "working", project_id: null,
  hide_on_display: false, started_at: new Date(Date.now() - 3_600_000).toISOString(), expires_at: new Date(Date.now() + 3_600_000).toISOString(),
  ended_at: null, end_reason: "", active: true, names_displayed: true, personal_opt_out_allowed: true });

it("goes back a page after checking out the last person on it", async () => {
  let checkedOut = false;
  api.staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/check-out")) { checkedOut = true; return {}; }
    if (path.endsWith("page=2")) {
      if (checkedOut) throw new StructuredApiError(404, { detail: "Invalid page." });
      return { count: 25, next: null, previous: "p1", results: [person(41, "Asha Rao")] };
    }
    return { count: checkedOut ? 24 : 25, next: checkedOut ? null : "p2", previous: null, results: [person(7, "Ben Ito")] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PresenceRoster makerspaceId={5} /></QueryClientProvider>);
  await screen.findAllByText("Ben Ito");
  fireEvent.click(screen.getByRole("button", { name: /Next/ }));
  fireEvent.click((await screen.findAllByRole("button", { name: "Check out Asha Rao" }))[0]);
  fireEvent.click(within(screen.getByRole("dialog", { name: "Check out Asha Rao?" })).getByRole("button", { name: "Check out" }));
  expect((await screen.findAllByText("Ben Ito")).length).toBeGreaterThan(0);
  expect(screen.queryByText("Invalid page.")).toBeNull();
});
