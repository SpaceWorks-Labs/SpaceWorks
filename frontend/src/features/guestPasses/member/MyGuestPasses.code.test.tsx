import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../../lib/api";
import { isGuestPassToken } from "../staff/GuestPassScan";
import { MyGuestPasses } from "./MyGuestPasses";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), memberRequest: vi.fn() }));
vi.mock("zxing-wasm/writer", () => ({ setZXingModuleOverrides: vi.fn(), writeBarcode: vi.fn(async () => ({ image: new Blob(["qr"]) })) }));

const CODE = `gp1.21.${"a1".repeat(16)}`;
const pass = { id: 21, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
  entitlements: {}, sponsor_name: "", waiver_accepted: true, waiver_required: false, payment_status: null, wallet_platforms: [], code: CODE };

function show(row: object) {
  vi.mocked(memberRequest).mockResolvedValue({ results: [row], count: 1, next: null, previous: null, visits_30d: 1, join_threshold: 3, should_prompt_join: false });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MyGuestPasses makerspaceId={3} paymentsHref="/pay" /></QueryClientProvider>);
}

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:qr");
  URL.revokeObjectURL = vi.fn();
});

it("shows the desk code as text and as a QR when no wallet is set up (2263a)", async () => {
  const writeText = vi.fn(async () => undefined);
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  show(pass);
  expect(await screen.findByText(CODE)).toBeVisible();
  expect(isGuestPassToken(CODE)).toBe(true);
  expect(await screen.findByRole("img", { name: "QR code of your guest pass" })).toHaveAttribute("src", "blob:qr");
  expect(screen.queryByRole("button", { name: /Wallet/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Copy code" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(CODE));
});

it.each(["revoked", "expired"])("shows no code on a %s pass", async (status) => {
  show({ ...pass, status, code: "" });
  expect(await screen.findByText("Day pass")).toBeVisible();
  expect(screen.queryByText("Pass code")).toBeNull();
});
