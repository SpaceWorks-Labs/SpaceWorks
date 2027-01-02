import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { EventBulkInvites } from "./EventBulkInvites";

const state = vi.hoisted(() => ({ mutate: vi.fn(), data: undefined as { created: number } | undefined }));
vi.mock("./eventCommunicationsApi", () => ({ useBulkEventInvites: () => ({ mutate: state.mutate, isPending: false, error: null, data: state.data }) }));
beforeEach(() => { state.mutate.mockReset(); state.data = undefined; });
const box = () => screen.getByRole("textbox", { name: "Invite by email (up to 200)" });

it("P5-F9: more than 200 addresses says why Submit is off, tied to the field", () => {
  render(<EventBulkInvites eventId={1} disabled={false} />);
  fireEvent.change(box(), { target: { value: Array.from({ length: 201 }, (_, i) => `p${i}@ex.org`).join("\n") } });
  expect(screen.getByText(/At most 200 addresses at a time/)).toBeInTheDocument();
  expect(box()).toHaveAccessibleDescription(expect.stringMatching(/At most 200/));
  expect(screen.getByRole("button", { name: "Add and email invitations" })).toBeDisabled();
});

it("P5-F9: invalid addresses are named before sending", () => {
  render(<EventBulkInvites eventId={1} disabled={false} />);
  fireEvent.change(box(), { target: { value: "ok@ex.org, nope" } });
  expect(screen.getByText("Not valid email addresses: nope")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Add and email invitations" })).toBeDisabled();
});

it("P5-F9: the result counts addresses that were already invited", () => {
  state.data = { created: 1 };
  const { rerender } = render(<EventBulkInvites eventId={1} disabled={false} />);
  state.data = undefined;
  rerender(<EventBulkInvites eventId={1} disabled={false} />);
  fireEvent.change(box(), { target: { value: "a@ex.org b@ex.org c@ex.org" } });
  fireEvent.click(screen.getByRole("button", { name: "Add and email invitations" }));
  expect(state.mutate).toHaveBeenCalledWith(["a@ex.org", "b@ex.org", "c@ex.org"], expect.any(Object));
  state.data = { created: 1 };
  rerender(<EventBulkInvites eventId={1} disabled={false} />);
  expect(screen.getByText("1 invitation added. 2 addresses were already invited.")).toBeInTheDocument();
});
