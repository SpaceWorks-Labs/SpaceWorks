import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { PurgeDialog, unsettledLines } from "../PurgeDialog";
import type { HealthCard } from "../spacesApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const card = { id: 7, name: "North Lab", slug: "north-lab" } as HealthCard;
const open = (onClose = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><PurgeDialog card={card} onClose={onClose} /></QueryClientProvider>);
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "north-lab" } });
  fireEvent.click(screen.getByRole("button", { name: "Purge for good" }));
  return onClose;
};

describe("purge refused for unsettled money (decision 1132a)", () => {
  beforeEach(() => vi.clearAllMocks());
  it("keeps the dialog open, says nothing was deleted and lists the amounts when the body carries them", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "purge_refused_unsettled_money", detail: "Unsettled money blocks the purge.",
      amounts: { pending_payments: { usd: "12.50" }, open_event_payouts_minor: { usd: 4000 } } }));
    const onClose = open();
    expect(await screen.findByRole("note")).toHaveTextContent(/Nothing was deleted/);
    expect(screen.getByText("Pending payments: 12.50 USD")).toBeInTheDocument();
    expect(screen.getByText(/Open event payouts: .*40/)).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
  });
  it("still says nothing was deleted for the route's re-wrapped lifecycle_refused", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "lifecycle_refused", detail: "Unsettled money blocks the purge (pending: 12 USD)." }));
    open();
    expect(await screen.findByRole("note")).toHaveTextContent(/Nothing was deleted/);
    expect(screen.queryByRole("listitem")).not.toBeInTheDocument();
  });
  it("reads no lines from a missing or malformed amounts body", () => {
    expect(unsettledLines(undefined)).toEqual([]);
    expect(unsettledLines("x")).toEqual([]);
  });
});

describe("outside copies the app cannot delete (2467)", () => {
  const show = (copies_out_of_reach: object[]) => render(<QueryClientProvider client={new QueryClient()}>
    <PurgeDialog card={{ ...card, backups: { copies_out_of_reach } } as HealthCard} onClose={vi.fn()} /></QueryClientProvider>);
  it("names each retired destination and how many copies lie there", () => {
    show([{ destination_name: "Cold store", copies: 3 }, { destination_name: "Old disk", copies: 1 }]);
    expect(screen.getByText("3 copies lie at a destination that is no longer connected: Cold store. The app cannot delete them. They hold the data until you delete them there.")).toBeVisible();
    expect(screen.getByText("1 copy lies at a destination that is no longer connected: Old disk. The app cannot delete it. It holds the data until you delete it there.")).toBeVisible();
  });
  it("says nothing when there are none", () => {
    show([]);
    expect(screen.queryByText(/no longer connected/)).not.toBeInTheDocument();
  });
});

describe("purge of an aborted import (decision 2305)", () => {
  const show = (import_purge: object) => render(<QueryClientProvider client={new QueryClient()}>
    <PurgeDialog card={{ ...card, lifecycle_state: "aborted", ...{ import_purge } }} onClose={vi.fn()} /></QueryClientProvider>);
  it("shows the money the old server settles, and still lets the purge go through", () => {
    show({ unsettled: { pending_payments: { usd: "12.50" }, open_event_payouts_minor: {} }, people_recorded: true });
    expect(screen.getByText("Pending payments: 12.50 USD")).toBeVisible();
    expect(screen.getByText(/settled on the old server/)).toBeVisible();
    expect(screen.getByText(/People who came only with this import are deleted too\./)).toBeVisible();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "north-lab" } });
    expect(screen.getByRole("button", { name: "Purge for good" })).toBeEnabled();
  });
  it("says that people stay when the import has no record of them, and nothing about money when none is owed", () => {
    show({ unsettled: { pending_payments: {}, open_event_payouts_minor: {} }, people_recorded: false });
    expect(screen.getByText(/so they stay\./)).toBeVisible();
    expect(screen.queryByText(/deleted too/)).not.toBeInTheDocument();
    expect(screen.queryByText(/settled on the old server/)).not.toBeInTheDocument();
  });
});

describe("purge of a space that moved away (backend-B07-r8 F1)", () => {
  beforeEach(() => vi.resetAllMocks());
  it("names the new server and waits until somebody checked that the space runs there", () => {
    render(<QueryClientProvider client={new QueryClient()}><PurgeDialog onClose={vi.fn()} card={{ ...card,
      ...{ moved_out: { server: "server-new", fingerprint: "abc123", moved_at: "2026-12-01T10:00:00Z" } } }} /></QueryClientProvider>);
    expect(screen.getByText(/server-new, fingerprint abc123.*may be the only complete copy/)).toBeVisible();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "north-lab" } });
    const purge = screen.getByRole("button", { name: "Purge for good" });
    expect(purge.matches(":disabled, [aria-disabled=true]")).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /switched on there/ }));
    expect(purge.matches(":disabled, [aria-disabled=true]")).toBe(false);
  });
  it("shows the move when only the server knows of it, asks, and sends the answer", async () => {
    staffRequest.mockRejectedValueOnce(apiError(409, { code: "space_moved_unconfirmed", detail: "This space moved.",
      moved_out: { server: "server-new", fingerprint: "abc123", moved_at: "2026-12-01T10:00:00Z" } })).mockResolvedValue(undefined);
    const onClose = open();
    const box = await screen.findByRole("checkbox", { name: /switched on there/ });
    expect(screen.getByText(/server-new, fingerprint abc123/)).toBeVisible();
    const purge = screen.getByRole("button", { name: "Purge for good" });
    expect(purge).toBeDisabled();
    fireEvent.click(box);
    fireEvent.click(purge);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    const sent = staffRequest.mock.calls.filter(([url]) => String(url).endsWith("/purge")).map(([, init]) => JSON.parse(init.body));
    expect(sent).toEqual([{ confirm_slug: "north-lab" }, { confirm_slug: "north-lab", confirm_moved: true }]);
  });
});
