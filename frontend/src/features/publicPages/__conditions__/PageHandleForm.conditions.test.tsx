import { PageHandleForm } from "../PageHandleForm";
import { editorFixture } from "../pageFixtures";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { ReactElement } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return { client, invalidate, ...view };
}


const owner = { kind: "makerspace", id: 7 } as const;
const path = "/admin/makerspaces/7/public-page/handle-availability/?handle=forge";

it("holds a pending availability check to one uncached read without changing the editor cache", async () => {
  let finish!: (value: unknown) => void;
  staffRequest.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const run = vi.fn();
  const { invalidate } = mount(<PageHandleForm state={editorFixture()} owner={owner} disabled={false} run={run} />);
  const check = screen.getByRole("button", { name: "Check availability" });
  fireEvent.click(check);
  await waitFor(() => expect(check).toBeDisabled());
  fireEvent.click(check);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, { cache: "no-store" });
  finish({ handle: "forge", available: true });
  expect(await screen.findByText("/forge is available. Claiming checks availability again.")).toBeVisible();
  expect(run).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
});

it("requires confirmation to release and unpublish and Cancel sends no request", () => {
  const run = vi.fn();
  mount(<PageHandleForm state={editorFixture()} owner={owner} disabled={false} run={run} />);
  const release = screen.getByRole("button", { name: "Release handle and unpublish" });
  fireEvent.click(release);
  const dialog = () => within(screen.getByRole("dialog", { name: "Release this handle and unpublish?" }));
  expect(dialog().getByText("The public address stops working. Your draft and history are kept. The released name is reserved for 30 days.")).toBeVisible();
  fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
  expect(run).not.toHaveBeenCalled();
  expect(staffRequest).not.toHaveBeenCalled();
  fireEvent.click(release);
  fireEvent.click(dialog().getByRole("button", { name: "Release handle and unpublish" }));
  expect(run).toHaveBeenCalledExactlyOnceWith({ action: "release_handle", version: 2 });
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it.", false],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action.", false],
  [503, "unavailable", "Handle checks are unavailable.", "Handle checks are unavailable.", true],
] as const)("reports handle check failure %s %s without losing the draft", async (status, code, detail, copy, retry) => {
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  const { client } = mount(<PageHandleForm state={editorFixture()} owner={owner} disabled={false} run={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Check availability" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.getByRole("textbox", { name: "Handle" })).toHaveValue("forge");
  if (retry) expect(screen.getByRole("button", { name: "Retry" })).toBeEnabled();
  else expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
