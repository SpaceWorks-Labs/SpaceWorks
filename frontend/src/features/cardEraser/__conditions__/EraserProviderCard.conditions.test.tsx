import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../lib/api";
import { EraserProviderCard } from "../EraserProviderCard";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/makerspaces/3/image-adapter";
const key = ["image-adapter", 3];
const configured = { configured: true, provider_url: "https://eraser.example.org", fingerprint: "012345",
  last_test_at: null, last_test_ok: null, last_test_error: "", effective: "space" };
const show = () => mount(<EraserProviderCard scope={{ kind: "space", makerspaceId: 3 }} />);

it("updates settings and invalidates audit after changing a service", async () => {
  const saved = { ...configured, provider_url: "https://new.example.org", fingerprint: "abcdef" };
  const secret = "replacement-test-secret";
  request.mockResolvedValueOnce(configured).mockResolvedValueOnce(saved);
  const { client, invalidate } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Replace service" }));
  fireEvent.change(screen.getByLabelText("Service address"), { target: { value: saved.provider_url } });
  fireEvent.change(screen.getByLabelText("Shared secret"), { target: { value: secret } });
  fireEvent.click(screen.getByRole("button", { name: "Save service" }));
  expect(await screen.findByText("https://new.example.org · Fingerprint abcdef")).toBeVisible();
  expect(request.mock.calls).toEqual([[path], [path, { method: "PATCH", body: JSON.stringify({ provider_url: saved.provider_url, secret }) }]]);
  expect(client.getQueryData(key)).toEqual(saved);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["audit"] });
});

it("confirms service removal with its consequence and Cancel sends nothing", async () => {
  request.mockResolvedValueOnce(configured).mockResolvedValueOnce({ ...configured, configured: false });
  show();
  const remove = await screen.findByRole("button", { name: "Remove" });
  fireEvent.click(remove);
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  const dialog = screen.getByRole("dialog", { name: "Remove the eraser service?" });
  expect(dialog).toHaveAccessibleDescription("This clears the saved address and secret. Background removal uses the platform service if it is available and allowed. This can't be undone.");
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  fireEvent.click(remove);
  fireEvent.click(within(screen.getByRole("dialog", { name: "Remove the eraser service?" })).getByRole("button", { name: "Remove service" }));
  expect(await screen.findByRole("button", { name: "Add service" })).toBeVisible();
  expect(request).toHaveBeenLastCalledWith(path, { method: "PATCH", body: JSON.stringify({ clear: true }) });
});

it("attaches server validation to the service address and keeps the entered URL", async () => {
  const message = "A space's provider must be a public https address.";
  request.mockResolvedValueOnce(configured).mockRejectedValueOnce(new StructuredApiError(400, {
    code: "invalid", provider_url: [message],
  }));
  const { client } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Replace service" }));
  const address = screen.getByLabelText("Service address");
  fireEvent.change(address, { target: { value: "http://new.example.org" } });
  fireEvent.click(screen.getByRole("button", { name: "Save service" }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "invalid" });
  expect(address).toHaveAccessibleDescription("A public https address, like https://eraser.example.org. A space's provider must be a public https address.");
  expect(address).toHaveValue("http://new.example.org");
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("explains a %s %s read and hides change controls", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { client } = show();
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getQueryState(key)?.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: /service|retry/i })).not.toBeInTheDocument();
});

it("explains a refused connection test without a retry control", async () => {
  request.mockResolvedValueOnce(configured).mockRejectedValueOnce(new StructuredApiError(403, {
    code: "permission_denied", detail: "You do not have permission to perform this action.",
  }));
  const { client, invalidate } = show();
  fireEvent.click(await screen.findByRole("button", { name: "Test connection" }));
  expect(await screen.findByText("You do not have permission to perform this action.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 403, code: "permission_denied" });
  expect(request.mock.calls).toEqual([[path], [`${path}/test`, { method: "POST" }]]);
  expect(invalidate).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
