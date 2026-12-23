import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { activatePseudoLocale, pseudo } from "../../test/pseudoLocale";
import { packSectionLabel } from "./spacePacksApi";
import { dueOptions } from "./PaymentDueBadge";
import { WarrantyStatusBadge } from "./WarrantyStatusBadge";

// screens-01b F27: a label read at render time follows the language; English left in a table does not.
it("translates the due states and the warranty status", () => {
  const restore = activatePseudoLocale(["Upcoming", "Due today", "Overdue", "Expiring soon"]);
  try {
    expect(dueOptions().map(([, label]) => label)).toEqual(["Upcoming", "Due today", "Overdue"].map(pseudo));
    render(<WarrantyStatusBadge status="expiring_soon" />);
    expect(screen.getByText(pseudo("Expiring soon"))).toBeInTheDocument();
  } finally { restore(); }
});

it("words every pack section it knows", () => { expect(packSectionLabel("settings")).not.toBe("settings"); });
