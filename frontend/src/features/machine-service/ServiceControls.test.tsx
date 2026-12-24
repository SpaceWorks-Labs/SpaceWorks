import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { QueueSummary } from "./QueueSummary";
import { ServiceCancelButton } from "./ServiceCancelButton";
import type { MachineQueueSummary } from "./types";

const summary = (over: Partial<MachineQueueSummary>): MachineQueueSummary =>
  ({ length: 2, eta_minutes: 90, estimated_clear_at: "2026-11-20T15:00:00Z", confidence: "high", ...over }) as MachineQueueSummary;

describe("QueueSummary", () => {
  const now = new Date("2026-11-20T13:30:00Z");

  it("renders nothing without a summary", () => {
    const { container } = render(<QueueSummary summary={null} now={now} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("says Free now when the queue is already clear, never an estimate", () => {
    render(<QueueSummary summary={summary({ length: 0, eta_minutes: 0 })} now={now} />);
    expect(screen.getByText("Free now")).toBeVisible();
    expect(screen.queryByText(/jobs? in line/)).toBeNull();
  });

  it("shows when the queue clears and how many jobs are in line", () => {
    render(<QueueSummary summary={summary({})} now={now} />);
    expect(screen.getByText(/Estimated queue clears in/)).toBeVisible();
    expect(screen.getByText("2 jobs in line")).toBeVisible();
    expect(screen.queryByText("Rough estimate")).toBeNull();
  });

  it("flags a rough estimate, and uses the singular for one job", () => {
    render(<QueueSummary summary={summary({ length: 1, confidence: "rough" })} now={now} />);
    expect(screen.getByText("Rough estimate")).toBeVisible();
    expect(screen.getByText("1 job in line")).toBeVisible();
  });

  it("never reads an unknown time as zero", () => {
    render(<QueueSummary summary={summary({ confidence: "unavailable", eta_minutes: null, estimated_clear_at: null })} now={now} />);
    expect(screen.getByText("Clear time unavailable")).toBeVisible();
    expect(screen.queryByText("Free now")).toBeNull();
  });
});

describe("ServiceCancelButton", () => {
  const setup = (onCancel: () => Promise<unknown>) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const spy = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><ServiceCancelButton title="Bracket" onCancel={onCancel}
      invalidate={[["service", "status"], ["service", "owner"]]} /></QueryClientProvider>);
    return spy;
  };

  it("asks first, and does nothing if the member keeps the job", () => {
    const onCancel = vi.fn().mockResolvedValue({});
    setup(onCancel);
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
    expect(screen.getByText(/This can't be undone/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Keep job" }));
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("cancels once confirmed, refreshes every listed view and then shows Cancelled", async () => {
    const onCancel = vi.fn().mockResolvedValue({});
    const spy = setup(onCancel);
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel job" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancelled" })).toBeDisabled());
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(spy).toHaveBeenCalledWith({ queryKey: ["service", "status"] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["service", "owner"] });
  });

  // Staff cancel jobs from the console, which has its own dialog; this button speaks to the member only (screens-09-r2 F12).
  it("tells staff the requester is notified, in the staff wording", () => {
    setup(vi.fn().mockResolvedValue({}));
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
    expect(screen.getByText(/If you have already paid, the space will review your refund/)).toBeVisible();
    expect(screen.queryByText(/the requester is told/)).toBeNull();
  });

  it("shows the refusal and leaves the job cancellable", async () => {
    setup(vi.fn().mockRejectedValue(new Error("Already collected")));
    fireEvent.click(screen.getByRole("button", { name: "Cancel job" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, cancel job" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Already collected");
    expect(screen.getByRole("button", { name: "Cancel job" })).toBeEnabled();
  });
});
