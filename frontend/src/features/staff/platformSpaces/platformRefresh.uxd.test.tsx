import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ActionDialog } from "./ActionDialog";
import { useCancelAnnouncement, useCreateAnnouncement } from "./announcementsApi";
import { useHostingDecision } from "./onboardingApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

// UX-D (1.0.0 audit, condition E): a platform mutation refreshes every list it changes, and a dialog whose
// request is in flight cannot be dismissed (its failure would otherwise be lost).
function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { invalidate, wrapper };
}

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 1 }); });

describe("platform lists refresh after a change", () => {
  it("approving a hosting request refreshes the Spaces health list and space lists (it creates a space)", async () => {
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useHostingDecision(3, "approve"), { wrapper });
    await act(async () => { await result.current.mutateAsync({}); });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "makerspaces"] });
  });

  it("declining a hosting request does not touch the space lists", async () => {
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useHostingDecision(3, "reject"), { wrapper });
    await act(async () => { await result.current.mutateAsync({}); });
    expect(invalidate).not.toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
  });

  it("publishing or cancelling an announcement refreshes the live banners", async () => {
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => ({ create: useCreateAnnouncement(), cancel: useCancelAnnouncement() }), { wrapper });
    await act(async () => { await result.current.create.mutateAsync({} as never); });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-notices"] });
    invalidate.mockClear();
    await act(async () => { await result.current.cancel.mutateAsync(1); });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["platform-notices"] });
  });
});

describe("lifecycle dialogs while a request is in flight", () => {
  it("ignores Escape and keeps the dialog open until the answer arrives", () => {
    const onCancel = vi.fn();
    render(<ActionDialog title="Archive North Lab" message="Members and staff lose access." confirmLabel="Archive" pending error={null}
      onSubmit={() => {}} onCancel={onCancel} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog", { name: "Archive North Lab" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Working/ })).toBeDisabled();
  });
});
