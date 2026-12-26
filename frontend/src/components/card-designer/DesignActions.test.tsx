import { act, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import type { CardDesign } from "./cardTypes";
import { DesignActions } from "./DesignActions";
import { doc } from "./designerFixtures.test";
import type { SaveStatus } from "./useCardDesign";

const { publish } = vi.hoisted(() => ({ publish: vi.fn() }));
vi.mock("./designerApi", () => {
  const inactive = () => ({ isError: false, isPending: false, error: null, mutateAsync: vi.fn() });
  return { usePublishDesign: () => ({ ...inactive(), mutateAsync: publish }),
    useSubmitDesign: inactive, useApproveDesign: inactive, useRejectDesign: inactive };
});

const design: CardDesign = {
  id: 7, domain: "member_cards", name: "Default", status: "draft", document: doc([]), revision: 4,
  plan_id: null, title_id: null, programme_id: null, organization_id: null, event_id: null, ticket_type_id: null,
  target_label: "Space default", published_revision: null, published_at: null, has_unpublished_changes: true,
  pending_approval: null, last_review: null, needs_approval: false, can_approve: false, can_edit: true,
  paused_reason: null, updated_at: "2026-12-03T00:00:00.000Z",
};

it("does not publish when flush fails and displays the existing save error", async () => {
  const save = vi.fn().mockResolvedValue(false);
  function Harness() {
    const [status, setStatus] = useState<SaveStatus>("pending");
    return <DesignActions design={design} saveStatus={status} saveError="Save failed." canEdit
      flush={async () => {
        const saved = await save();
        setStatus("error");
        return saved;
      }}
      onRetry={() => undefined} onReload={() => undefined} />;
  }
  render(<Harness />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Publish" })); });
  expect(save).toHaveBeenCalledTimes(1);
  expect(publish).toHaveBeenCalledTimes(0);
  expect(screen.getByRole("alert")).toHaveTextContent(/^Save failed\. Try again$/);
});

it("flushes and publishes once when Publish is clicked twice before saving finishes", async () => {
  let finishFlush!: (saved: boolean) => void;
  const flush = vi.fn(() => new Promise<boolean>((resolve) => { finishFlush = resolve; }));
  publish.mockReset().mockResolvedValue(undefined);
  render(<DesignActions design={design} saveStatus="pending" saveError={null} canEdit
    flush={flush} onRetry={() => undefined} onReload={() => undefined} />);
  const button = screen.getByRole("button", { name: "Publish" });

  act(() => {
    fireEvent.click(button);
    fireEvent.click(button);
  });
  expect(button).toBeDisabled();
  expect(flush).toHaveBeenCalledTimes(1);
  expect(publish).toHaveBeenCalledTimes(0);

  await act(async () => { finishFlush(true); });
  expect(publish).toHaveBeenCalledExactlyOnceWith({});
  expect(button).toBeEnabled();
});

it.each([
  ["pending", "", "Revision 4 was submitted for approval."],
  ["pending", "Ready to print", "Revision 4 was submitted for approval: “Ready to print”"],
  ["rejected", "", "Revision 4 was sent back."],
  ["rejected", "Check the logo", "Revision 4 was sent back: “Check the logo”"],
] as const)("shows the full %s review message with note %j", (decision, note, message) => {
  const review = { id: 1, revision: 4, decision, note, created_at: design.updated_at };
  const reviewed: CardDesign = { ...design, needs_approval: true, last_review: review,
    status: decision === "pending" ? "pending_approval" : "draft",
    pending_approval: decision === "pending" ? review : null };
  render(<DesignActions design={reviewed} saveStatus="pending" saveError={null} canEdit
    flush={async () => true} onRetry={() => undefined} onReload={() => undefined} />);
  expect(screen.getByText(message, { exact: true })).toBeVisible();
});
