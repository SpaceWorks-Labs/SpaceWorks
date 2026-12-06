import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, memberRequest, StructuredApiError } from "../../../lib/api";
import { CutoutPanel } from "../CutoutPanel";
import { cutoutKeys, type Cutout } from "../api";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn(), memberRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); vi.mocked(memberRequest).mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const staff = { scope: "staff", photoPath: "/admin/member-cards/7/photo" } as const;
const member = { scope: "member", cardPath: "/member/cards/member_card/7" } as const;
const original: Cutout = { available: true, state: "none", error_code: "", use: "original", image_url: "", width: 0, height: 0,
  requested_at: null, opted_out: false, notice: "The service processes your photo when requested." };
const done: Cutout = { ...original, state: "done", image_url: "https://signed.test/cutout.png" };

it("updates the member cache when opting out and no longer offers to send the photo", async () => {
  const result = { ...original, opted_out: true };
  vi.mocked(memberRequest).mockResolvedValueOnce(original).mockResolvedValueOnce(result);
  const changed = vi.fn();
  const { client } = mount(<CutoutPanel target={member} onChanged={changed} />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Never send my photo to the background-removal service" }));
  await waitFor(() => expect(changed).toHaveBeenCalledTimes(1));
  expect(memberRequest).toHaveBeenLastCalledWith("/member/cards/member_card/7/photo/cutout", { method: "PUT", body: JSON.stringify({ opted_out: true }) });
  expect(client.getQueryData(cutoutKeys.one(member))).toEqual(result);
  expect(screen.queryByRole("button", { name: "Remove background" })).not.toBeInTheDocument();
});

it("discloses that discarding is irreversible and keeps the original before sending DELETE", async () => {
  request.mockResolvedValueOnce(done).mockResolvedValueOnce(original);
  mount(<CutoutPanel target={staff} />);
  const discard = await screen.findByRole("button", { name: "Discard cut-out" });
  fireEvent.click(discard);
  expect(request).not.toHaveBeenCalledWith("/admin/member-cards/7/photo-cutout", { method: "DELETE" });
  const first = screen.getByRole("dialog", { name: "Discard this cut-out?" });
  expect(first).toHaveAccessibleDescription("This deletes the cut-out and keeps the original photo. This can't be undone.");
  fireEvent.click(within(first).getByRole("button", { name: "Cancel" }));
  expect(request).toHaveBeenCalledTimes(1);
  fireEvent.click(discard);
  fireEvent.click(within(screen.getByRole("dialog", { name: "Discard this cut-out?" })).getByRole("button", { name: "Discard cut-out" }));
  await waitFor(() => expect(request).toHaveBeenLastCalledWith("/admin/member-cards/7/photo-cutout", { method: "DELETE" }));
});

it.each([
  [400, "eraser_not_configured", "No eraser service is set up for this space.", "No eraser service is set up for this space."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("leaves the original selected on a %s %s refusal", async (status, code, detail, message) => {
  request.mockResolvedValueOnce(original).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const { client } = mount(<CutoutPanel target={staff} />);
  fireEvent.click(await screen.findByRole("button", { name: "Remove background" }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(client.getQueryData(cutoutKeys.one(staff))).toEqual(original);
  expect(screen.queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
});

it("shows nothing when the feature-off response conceals the cutout", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const { client, container } = mount(<CutoutPanel target={staff} />);
  await waitFor(() => expect(client.getQueryState(cutoutKeys.one(staff))?.error).toMatchObject({ status: 404, code: "not_found" }));
  expect(container).toBeEmptyDOMElement();
});

it("explains a concealed opt-out refusal without updating cached consent", async () => {
  vi.mocked(memberRequest).mockResolvedValueOnce(original)
    .mockRejectedValueOnce(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  const { client } = mount(<CutoutPanel target={member} />);
  const optOut = await screen.findByRole("checkbox", { name: "Never send my photo to the background-removal service" });
  fireEvent.click(optOut);
  await waitFor(() => expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 404, code: "not_found" }));
  expect(await screen.findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(optOut).not.toBeChecked();
  expect(client.getQueryData(cutoutKeys.one(member))).toEqual(original);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
