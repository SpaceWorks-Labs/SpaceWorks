import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../../lib/api";
import { PhotoReviewDialog, photoReviewKey } from "../PhotoReviewDialog";
import type { MemberCard } from "../types";

vi.mock("../../../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset();  });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/member-cards/9/photo-review";
const photo = { photo_review_state: "pending", photo_url: "https://signed.test/face.png" };
const card = { id: 9, printed_name: "Grace Hopper", photo_review_state: "pending" } as MemberCard;
function show() {
  const close = vi.fn();
  const decide = vi.fn();
  return { ...mount(<PhotoReviewDialog makerspaceId={5} card={card} onClose={close} onDecided={decide} />), close, decide };
}

it("approves one review while pending and invalidates the card list and decision hub", async () => {
  let finish!: (value: unknown) => void;
  request.mockResolvedValueOnce(photo).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const { decide, invalidate } = show();
  expect(await screen.findByAltText("Photo for Grace Hopper")).toBeVisible();
  const approve = screen.getByRole("button", { name: "Approve photo" });
  fireEvent.click(approve);
  await waitFor(() => expect(approve).toBeDisabled());
  fireEvent.click(approve);
  expect(request.mock.calls).toEqual([[path], [path, { method: "POST", body: JSON.stringify({ decision: "approve" }) }]]);
  finish({ ...card, photo_review_state: "approved" });
  await waitFor(() => expect(decide).toHaveBeenCalledExactlyOnceWith("approve"));
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ["member-cards", 5] }], [{ queryKey: ["requests-hub", 5] }]]);
});

it("explains that rejecting deletes the photo and closing sends no decision", async () => {
  request.mockResolvedValue(photo);
  const { close } = show();
  await screen.findByAltText("Photo for Grace Hopper");
  fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
  const note = screen.getByRole("textbox", { name: "Why is it not accepted? The member sees this." });
  fireEvent.change(note, { target: { value: "Face not visible" } });
  fireEvent.click(screen.getByRole("button", { name: "Reject photo" }));
  const confirmation = screen.getByRole("dialog", { name: "Reject this photo?" });
  expect(confirmation).toHaveAccessibleDescription("This deletes the photo, and the member sees your note. This can't be undone.");
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  fireEvent.click(within(confirmation).getByRole("button", { name: "Cancel" }));
  expect(note).toHaveValue("Face not visible");
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
  const review = screen.getByRole("dialog", { name: "Review card photo" });
  fireEvent.click(within(review).getByRole("button", { name: "Close" }));
  expect(close).toHaveBeenCalledTimes(1);
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("puts a server refusal on the rejection note and keeps the text", async () => {
  request.mockResolvedValueOnce(photo).mockRejectedValueOnce(new StructuredApiError(400, { code: "invalid", note: ["Say why the photo was not accepted."] }));
  const { client, decide } = show();
  await screen.findByAltText("Photo for Grace Hopper");
  fireEvent.click(screen.getByRole("button", { name: "Reject…" }));
  const note = screen.getByRole("textbox", { name: "Why is it not accepted? The member sees this." });
  fireEvent.change(note, { target: { value: "Face not visible" } });
  fireEvent.click(screen.getByRole("button", { name: "Reject photo" }));
  const confirmation = screen.getByRole("dialog", { name: "Reject this photo?" });
  fireEvent.click(within(confirmation).getByRole("button", { name: "Reject photo" }));
  expect(await screen.findByText("Say why the photo was not accepted.")).toBeVisible();
  expect(request.mock.calls).toEqual([[path], [path, { method: "POST", body: JSON.stringify({ decision: "reject", note: "Face not visible" }) }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "invalid" });
  expect(note).toHaveAccessibleDescription("Say why the photo was not accepted.");
  expect(note).toHaveValue("Face not visible");
  expect(decide).not.toHaveBeenCalled();
});

it.each([
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
] as const)("blocks review actions and explains a %s %s photo read", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const { client } = show();
  await waitFor(() => expect(client.getQueryState(photoReviewKey(5, 9))?.error).toMatchObject({ status, code }));
  expect(await screen.findByText(message)).toBeVisible();
  expect(screen.getByRole("button", { name: "Approve photo" })).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Reject…" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});
