import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Makerspace } from "../panels/shared";
import { TechniciansPanel } from "./TechniciansPanel";

const row = (id: number, name: string, outside: boolean) => ({
  id, kind: "in_house", person_id: id, name, email: "", phone: "", telegram_handle: "", channels: [], notes: "",
  is_archived: false, coverage: [], consent: { email: true, telegram: false, whatsapp: false, sms: false },
  opt_in_pending: false, outside_my_unit: outside,
});

vi.mock("./techniciansApi", async () => ({
  ...await vi.importActual<typeof import("./techniciansApi")>("./techniciansApi"),
  useTechnicians: () => ({ data: [row(1, "Near", false), row(2, "Far", true)], isLoading: false, isError: false }),
}));

describe("TechniciansPanel for staff limited to a unit", () => {
  it("names a technician outside the unit and offers no way to change them", () => {
    render(<TechniciansPanel makerspace={{ id: 7 } as Makerspace} canSetCoverage={false} />);
    expect(screen.getByRole("button", { name: /Near/ })).toBeInTheDocument();
    expect(screen.getByText("Far")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Far/ })).toBeNull();
    expect(screen.getByText(/Outside your unit/)).toBeInTheDocument();
  });
});
