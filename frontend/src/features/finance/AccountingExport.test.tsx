import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountingExport } from "./AccountingExport";

const { staffRequest, downloadStaffFile } = vi.hoisted(() => ({ staffRequest: vi.fn(), downloadStaffFile: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<object>("../../lib/api")), staffRequest, downloadStaffFile }));

function wrap() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><AccountingExport makerspaceId={7} /></QueryClientProvider>);
}
const body = { line_count: 6, totals: { INR: { debit: "170.00", credit: "170.00" } }, preview: [] };

beforeEach(() => { staffRequest.mockReset(); downloadStaffFile.mockReset(); });

describe("AccountingExport", () => {
  it("previews the journal for the space and downloads the CSV for the chosen dates", async () => {
    staffRequest.mockResolvedValue(body);
    wrap();
    expect(await screen.findByText("6 journal lines.")).toBeInTheDocument();
    expect(staffRequest.mock.calls[0][0]).toMatch(/^\/admin\/makerspace\/7\/finance\/accounting-export\?.*output=preview/);
    fireEvent.click(screen.getByRole("button", { name: "Download CSV" }));
    await waitFor(() => expect(downloadStaffFile).toHaveBeenCalledTimes(1));
    expect(downloadStaffFile.mock.calls[0][0]).toMatch(/output=csv/);
  });

  it("says so when nothing was recorded and offers no download", async () => {
    staffRequest.mockResolvedValue({ line_count: 0, totals: {}, preview: [] });
    wrap();
    expect(await screen.findByText("Nothing was recorded in these dates.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download CSV" })).toBeDisabled();
  });

  it("refuses an end date before the start without asking the server", async () => {
    staffRequest.mockResolvedValue(body);
    wrap();
    await screen.findByText("6 journal lines.");
    staffRequest.mockClear();
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2000-01-01" } });
    expect(await screen.findByText("The end date is before the start date.")).toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalled();
  });
});
