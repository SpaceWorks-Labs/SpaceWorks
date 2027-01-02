import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { HardwareRequest } from "../panels/Queues";
import { HandoverItems, initialResolutions } from "./HandoverItems";

it("names the three counts in the reader's language (screens-04 F6)", () => {
  const locale = i18n.locale;
  i18n.loadAndActivate({ locale: "fr", messages: { [generateMessageId("Returned")]: "Rendu", [generateMessageId("Damaged")]: "Abîmé", [generateMessageId("Missing")]: "Manquant" } });
  try {
    const row = { items: [{ id: 1, product_name: "Drill bits", issued_quantity: 3, returned_quantity: 0, damaged_quantity: 0, missing_quantity: 0 }] } as unknown as HardwareRequest;
    render(<HandoverItems row={row} mode="return" resolutions={initialResolutions(row)} onChange={vi.fn()} />);
    for (const name of ["Rendu", "Abîmé", "Manquant"]) expect(screen.getByRole("spinbutton", { name })).toBeVisible();
  } finally { i18n.activate(locale); }
});
