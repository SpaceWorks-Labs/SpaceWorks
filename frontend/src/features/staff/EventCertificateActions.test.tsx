import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventCertificateActions } from "./EventCertificateActions";

const { mutate } = vi.hoisted(() => ({ mutate: vi.fn() }));
vi.mock("./eventFeedbackApi", () => ({
  useCertificateAction: () => ({ mutate, isPending: false, error: null }),
  useCertificateDownload: () => ({ mutate: vi.fn(), isPending: false, error: null }),
}));

const certificate = { id: 9, status: "active", revision: 2 } as never;

describe("EventCertificateActions", () => {
  beforeEach(() => { mutate.mockReset(); });

  it("asks before revoking and only revokes on confirm", async () => {
    render(<EventCertificateActions certificate={certificate} eventId={1} makerspaceId={2} />);
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke" }));
    expect(mutate).toHaveBeenCalledWith(9, expect.anything());
  });

  it("does nothing when the confirmation is cancelled", async () => {
    render(<EventCertificateActions certificate={certificate} eventId={1} makerspaceId={2} />);
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(mutate).not.toHaveBeenCalled();
  });
});
