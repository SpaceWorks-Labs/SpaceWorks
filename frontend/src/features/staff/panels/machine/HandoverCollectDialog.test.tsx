import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { HandoverCollectDialog } from "./HandoverCollectDialog";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

it("a hand-over that is being sent cannot be closed, so its answer never closes the next one (screens-02b-r2 F7)", async () => {
  staffRequest.mockImplementation(() => new Promise(() => undefined));
  const onClose = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><HandoverCollectDialog job={{ id: 5, title: "Gear" } as never} makerspaceId={1} onDone={vi.fn()} onClose={onClose} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Mark collected" }));
  await screen.findByText("Saving…");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(onClose).not.toHaveBeenCalled();
});
