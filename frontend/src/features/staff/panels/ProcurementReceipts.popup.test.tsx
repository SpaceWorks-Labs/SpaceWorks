import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest }));
import { ProcurementReceipts } from "./ProcurementReceipts";

const receipt = { id: 8, created_at: "2026-12-01T10:00:00Z", uploaded_by: 1, uploaded_by_username: "ann" };
const mount = () => render(<QueryClientProvider client={new QueryClient()}><ProcurementReceipts itemId={3} receipts={[receipt]} onChanged={vi.fn()} /></QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://files.test"); });
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); });

it("r2 F6: the receipt tab opens inside the click, before the link request answers", async () => {
  const tab = { opener: {}, location: { href: "" }, close: vi.fn() };
  const open = vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
  let answer!: (value: { url: string }) => void;
  staffRequest.mockReturnValue(new Promise(resolve => { answer = resolve; }));
  mount();
  fireEvent.click(screen.getByRole("button", { name: "View" }));
  expect(open).toHaveBeenCalledWith("", "_blank");
  expect(tab.opener).toBeNull();
  answer({ url: "https://files.test/receipt" });
  await waitFor(() => expect(tab.location.href).toBe("https://files.test/receipt"));
});

it("r2 F6: a blocked pop-up is reported instead of doing nothing", async () => {
  vi.spyOn(window, "open").mockReturnValue(null);
  mount();
  fireEvent.click(screen.getByRole("button", { name: "View" }));
  expect(await screen.findByText("The receipt could not open in a new tab. Allow pop-ups for this site and try again.")).toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalled();
});
