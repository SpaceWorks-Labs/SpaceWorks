import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { StructuredApiError } from "../../../lib/api/errors";
import { ChatTemplatesSection } from "./ChatTemplatesSection";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);

const page = <T,>(results: T[]) => ({ count: results.length, next: null, previous: null, results });
const template = { id: 4, feature: "hardware_requests", event: "accepted", text_body: "New request {{ id }}", is_active: true,
  updated_at: "2026-11-01T10:00:00Z" };
const BASE = "/admin/platform/spaces/2/chat-templates";

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><ChatTemplatesSection /></QueryClientProvider>);
}

async function chooseSpace() {
  const select = await screen.findByRole("combobox", { name: "Space" });
  await screen.findByRole("option", { name: "North Lab" });
  fireEvent.change(select, { target: { value: "2" } });
}

describe("ChatTemplatesSection", () => {
  beforeEach(() => {
    request.mockReset();
    request.mockImplementation(async (path, init) => {
      if (path.startsWith("/admin/platform/space-health")) return page([{ id: 2, name: "North Lab" }]) as never;
      if (init?.method === "POST") throw new StructuredApiError(400, { event: ["Unknown event."] });
      if (init?.method === "DELETE") return undefined as never;
      return { ...page([template]), choices: [{ feature: "certifications", event: "expiring" }, { feature: "hardware_requests", event: "accepted" }] } as never;
    });
  });

  it("lists a space's templates and deletes one back to the built-in text", async () => {
    renderSection();
    await chooseSpace();
    expect(await screen.findByText(/^Hardware requests? · Accepted$/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete the Accepted template" }));
    expect(screen.getByText(/goes back to the built-in text/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Delete template" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith(`${BASE}/4`, { method: "DELETE" }, "platform"));
  });

  it("says when a stored template cannot be used and the built-in text is sent (decision 2227)", async () => {
    const broken = { ...template, id: 5, event: "rejected", text_body: "{% lorem %}", problem: "Chat template has invalid syntax: Invalid block tag 'lorem'." };
    request.mockImplementation(async path => (path.startsWith("/admin/platform/space-health")
      ? page([{ id: 2, name: "North Lab" }]) : { ...page([{ ...template, problem: "" }, broken]), choices: [] }) as never);
    renderSection();
    await chooseSpace();
    expect(await screen.findByText("This template cannot be used, so the built-in text is sent instead.")).toBeInTheDocument();
    expect(screen.getByText(/Invalid block tag 'lorem'\. Edit the message to fix it\./)).toBeInTheDocument();
    expect(screen.getByText("Built-in text is sent")).toBeInTheDocument();
    expect(screen.getAllByText("In use", { selector: "span" })).toHaveLength(1);
  });

  it("shows a server refusal under the event field", async () => {
    renderSection();
    await chooseSpace();
    fireEvent.click(await screen.findByRole("button", { name: "New template" }));
    const form = screen.getByRole("form", { name: "New chat template" });
    // screens-04 F22: both are lists from the server, so a typo cannot save a template that never matches.
    const feature = within(form).getByRole("combobox", { name: "Feature" });
    const event = within(form).getByRole("combobox", { name: "Event" });
    expect(event).toBeDisabled();
    fireEvent.change(feature, { target: { value: "hardware_requests" } });
    expect(within(event).queryByRole("option", { name: /expiring/i })).toBeNull();
    fireEvent.change(event, { target: { value: "accepted" } });
    fireEvent.change(screen.getAllByRole("textbox", { name: "Message" })[0], { target: { value: "Hi" } });
    fireEvent.submit(form);
    expect(await screen.findByText("Unknown event.")).toBeInTheDocument();
  });
});
