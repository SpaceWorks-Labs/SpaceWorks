import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SelfHostMoveCard } from "./SelfHostMoveCard";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const PATH = "/admin/makerspace/7/selfhost-move-request";
const REQUEST = {
  id: "move-1", status: "requested", status_label: "Requested", note: "Soon", requested_at: new Date().toISOString(),
  decided_at: null, decision_note: "", exported_at: null,
};

function renderCard() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <SelfHostMoveCard makerspaceId={7} />
  </QueryClientProvider>);
}

beforeEach(() => { staffRequest.mockReset(); });

describe("SelfHostMoveCard", () => {
  it("sends a request with the note and then shows its status instead of the form", async () => {
    staffRequest.mockImplementation((_path: string, options?: RequestInit) =>
      Promise.resolve(options?.method === "POST" ? { request: REQUEST } : { request: null }));
    renderCard();
    fireEvent.change(await screen.findByRole("textbox", { name: /note for the platform operator/i }),
      { target: { value: "Soon" } });
    fireEvent.click(screen.getByRole("button", { name: "Request a move to self-host" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(PATH, { method: "POST", body: JSON.stringify({ note: "Soon" }) }));
    expect(await screen.findByText("Your move request")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(PATH);
    expect(screen.queryByRole("button", { name: "Request a move to self-host" })).toBeNull();
    expect(screen.getByText(/you do not download anything here/i)).toBeVisible();
  });

  it("explains instead of the form to a manager limited to one unit (decision 2304)", async () => {
    staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("member-units") ? { scoped: true, units: [] } : { request: null }));
    renderCard();
    expect(await screen.findByText("Your role is limited to one unit, so you can't change this.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request a move to self-host" })).toBeNull();
  });

  it("says how long changes wait when the export starts, with the server's number", async () => {
    staffRequest.mockResolvedValue({ request: null, upload_pause_minutes: 15 });
    renderCard();
    expect(await screen.findByText(/nobody can save changes for about 15 minutes/)).toBeVisible();
  });

  it("says before the form that a server without encryption cannot move a space (decision 2399)", async () => {
    staffRequest.mockResolvedValue({ request: null, encryption_on: false });
    renderCard();
    expect(await screen.findByText(/cannot move a space yet, because encryption of personal data is off/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Open the guide" })).toHaveAttribute("href", expect.stringContaining("scoped-pii-encryption.md"));
    expect(screen.getByRole("button", { name: "Request a move to self-host" })).toBeDisabled();
    expect(screen.getByText(/The server you move to needs encryption/)).toBeVisible();
  });

  it("names only the other server's need when this one encrypts", async () => {
    staffRequest.mockResolvedValue({ request: null, encryption_on: true });
    renderCard();
    expect(await screen.findByText(/The server you move to needs encryption/)).toBeVisible();
    expect(screen.queryByText(/cannot move a space yet/)).toBeNull();
    expect(screen.getByRole("button", { name: "Request a move to self-host" })).toBeEnabled();
  });

  it("lets a declined space ask again and shows the operator's note", async () => {
    staffRequest.mockResolvedValue({ request: { ...REQUEST, status: "rejected", status_label: "Rejected", decision_note: "Not yet" } });
    renderCard();
    expect(await screen.findByText("Not yet")).toBeVisible();
    expect(screen.getByRole("button", { name: "Request a move to self-host" })).toBeEnabled();
  });
});
