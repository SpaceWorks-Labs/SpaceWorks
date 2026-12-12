import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { RegisterFilters } from "./RegisterFilters";
import { REGISTER_FILTER_DEFAULTS, registerFilterParams } from "./registerModel";

vi.mock("../../../lib/api", async (importOriginal) => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

function show(detailsOn: boolean, onChange = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RegisterFilters makerspaceId={9} values={REGISTER_FILTER_DEFAULTS} onChange={onChange}
    titlesOn={false} unitsOn={false} detailsOn={detailsOn} /></QueryClientProvider>);
  return onChange;
}

beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(staffRequest).mockResolvedValue([]); });

describe("register 'incomplete details' filter (join package, decision 10)", () => {
  it("offers the filter only while the switch is on", () => {
    show(false);
    expect(screen.queryByLabelText("Details")).toBeNull();
  });

  it("offers incomplete and complete and reports the choice under the `details` key", () => {
    const onChange = show(true);
    const select = screen.getByLabelText("Details");
    expect(Array.from((select as HTMLSelectElement).options).map(option => option.value)).toEqual(["", "incomplete", "complete"]);
    fireEvent.change(select, { target: { value: "incomplete" } });
    expect(onChange).toHaveBeenCalledWith("details", "incomplete");
  });

  it("sends the filter in the shared contract only when chosen", () => {
    expect(registerFilterParams(REGISTER_FILTER_DEFAULTS)).toEqual({});
    expect(registerFilterParams({ ...REGISTER_FILTER_DEFAULTS, details: "incomplete" })).toEqual({ details: "incomplete" });
  });
});
