import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberVerifierPanel } from "../MemberVerifierPanel";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
const post = vi.fn();
beforeEach(() => {
  post.mockReset();
  request.mockReset();
  request.mockImplementation(async (url, options) => options?.method === "POST"
    ? post(url, options) : { results: [], next: null });
});
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/member/makerspaces/7/verification";
const body = (verified: boolean) => ({ method: "POST", body: JSON.stringify({ membership_id: 12, verified }) });

it("verifies once, confirms before removal and refreshes member data", async () => {
  let finish!: (value: { display_name: string }) => void;
  post.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; })).mockResolvedValue({ display_name: "Ada" });
  const invalidate = vi.spyOn(show(<MemberVerifierPanel makerspaceId={7} />), "invalidateQueries");
  const verify = screen.getByRole("button", { name: "Verify member" });
  expect(verify).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
  fireEvent.click(verify);
  await waitFor(() => expect(verify).toBeDisabled());
  fireEvent.click(verify);
  expect(post.mock.calls).toEqual([[path, body(true)]]);
  finish({ display_name: "Ada" });
  expect(await screen.findByText("Verification recorded for Ada.")).toBeVisible();
  const remove = screen.getByRole("button", { name: "Remove verification…" });
  fireEvent.click(remove);
  let dialog = screen.getByRole("dialog", { name: "Remove verification for membership #12?" });
  expect(within(dialog).getByText("That member is no longer shown as verified until someone verifies them again.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(post.mock.calls).toEqual([[path, body(true)]]);
  fireEvent.click(remove);
  dialog = screen.getByRole("dialog", { name: "Remove verification for membership #12?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Remove verification" }));
  expect(await screen.findByText("Verification removed for Ada.")).toBeVisible();
  expect(post.mock.calls).toEqual([[path, body(true)], [path, body(false)]]);
  expect(invalidate).toHaveBeenNthCalledWith(1, { queryKey: ["member"] });
  expect(invalidate).toHaveBeenNthCalledWith(2, { queryKey: ["member"] });
});

for (const [title, status, code, detail, message] of [
  ["shows permission_denied when verifying without Retry", 403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  ["shows not_found when verifying without Retry", 404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const) {
  it(title, async () => {
    post.mockRejectedValue(new StructuredApiError(status, { code, detail }));
    show(<MemberVerifierPanel makerspaceId={7} />);
    fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify member" }));
    expect(await screen.findByText(message)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(screen.queryByText("Verification recorded for Ada.")).toBeNull();
  });
}

it("explains member verification being disabled without Retry", async () => {
  const detail = "membership is turned off for this makerspace.";
  post.mockRejectedValue(new StructuredApiError(404, { code: "module_disabled", detail }));
  show(<MemberVerifierPanel makerspaceId={7} />);
  fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify member" }));
  expect(await screen.findByText(detail)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("retries the same verification after an outage", async () => {
  post.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Verification is unavailable." }))
    .mockResolvedValue({ display_name: "Ada" });
  show(<MemberVerifierPanel makerspaceId={7} />);
  fireEvent.change(screen.getByLabelText("Membership ID"), { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify member" }));
  expect(await screen.findByText("Verification is unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Verification recorded for Ada.")).toBeVisible();
  expect(post.mock.calls).toEqual([[path, body(true)], [path, body(true)]]);
});
