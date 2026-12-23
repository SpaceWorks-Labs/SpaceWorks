import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { CreateInvoiceDialog, RecordPaymentDialog } from "./InvoiceDialogs";
import type { HostingInvoice } from "./plansApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const zone = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "Asia/Kolkata";
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-23T02:00:00+05:30") });
  staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
});
afterEach(() => { vi.useRealTimers(); if (zone === undefined) delete process.env.TZ; else process.env.TZ = zone; });

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

it("a payment recorded at 02:00 in India is received today, not yesterday (screens-04 F21)", () => {
  wrap(<RecordPaymentDialog invoice={{ id: 3, number: "H-3", amount_minor: 5000, currency: "INR", makerspace_name: "Lab" } as HostingInvoice} onClose={vi.fn()} />);
  expect(screen.getByLabelText("Received on")).toHaveValue("2026-12-23");
});

it("a new invoice at 02:00 in India is due today, not yesterday", () => {
  wrap(<CreateInvoiceDialog onClose={vi.fn()} />);
  expect(screen.getByLabelText("Due on")).toHaveValue("2026-12-23");
});
