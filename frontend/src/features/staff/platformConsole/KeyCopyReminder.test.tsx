import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { expectNoA11yViolations } from "../../../test/axe";
import { KeyCopyReminder } from "./KeyCopyReminder";

vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const PATH = "/admin/platform/backup-settings";
const due = { key_copy_due: true, key_copies: [
  { kind: "platform", file: "/var/lib/spaceworks/ops/work/age-identity.txt" },
  { kind: "server", file: "/var/lib/spaceworks/ops/restore-key/identity.txt" }] };

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><KeyCopyReminder /></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); });

it("names each file and goes away only after the operator confirms", async () => {
  request.mockImplementation(async (_path, init) => (init?.method === "PATCH" ? { ...due, key_copy_due: false } : due) as never);
  const { container } = mount();
  expect(await screen.findByRole("heading", { name: "Copy your key files off the server" })).toBeInTheDocument();
  expect(screen.getByText("/var/lib/spaceworks/ops/work/age-identity.txt")).toBeInTheDocument();
  expect(screen.getByText("/var/lib/spaceworks/ops/restore-key/identity.txt")).toBeInTheDocument();
  await expectNoA11yViolations(container);
  const button = screen.getByRole("button", { name: "Confirm the copy" });
  expect(button).toBeDisabled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.click(button);
  await waitFor(() => expect(screen.queryByRole("heading")).toBeNull());
  expect(request).toHaveBeenCalledWith(PATH, { method: "PATCH", body: JSON.stringify({ confirm_key_copy: true }) });
});

it("keeps the reminder and says why when saving fails", async () => {
  request.mockImplementation(async (_path, init) => { if (init?.method === "PATCH") throw new Error("No connection."); return due as never; });
  mount();
  fireEvent.click(await screen.findByRole("checkbox"));
  fireEvent.click(screen.getByRole("button", { name: "Confirm the copy" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Copy your key files off the server" })).toBeInTheDocument();
});

it("shows nothing once the copy is confirmed", async () => {
  request.mockResolvedValue({ ...due, key_copy_due: false } as never);
  const { container } = mount();
  await waitFor(() => expect(request).toHaveBeenCalled());
  expect(container).toBeEmptyDOMElement();
});

it("says that the reminder could not be loaded, and shows it after another try", async () => {
  request.mockRejectedValueOnce(new Error("offline")).mockResolvedValue(due as never);
  mount();
  expect(await screen.findByText(/Couldn't load the key file reminder/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByRole("heading", { name: "Copy your key files off the server" })).toBeVisible();
});
