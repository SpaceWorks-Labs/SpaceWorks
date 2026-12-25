/** line-web-04a-r5 F3: a receipt never prints a raw method code such as "bank_transfer". */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { ShopReceiptDocument } from "./ShopReceiptDocument";
import type { ShopReceipt } from "./staffShopOrdersApi";

it("prints a bank transfer in words", () => {
  const receipt = { order_id: 9, space_name: "Lab", supplier_gstin: "", document_number: "", document_title: "", issued_at: null,
    buyer_name: "", pickup_code: "K7", channel: "desk", currency: "inr", lines: [], subtotal: "5", discount_total: "0", tax_total: "0",
    total: "5", status: "paid", paid: true, method: "bank_transfer", notes: [] } as unknown as ShopReceipt;
  const { container } = render(<ShopReceiptDocument receipt={receipt} format="a4" />);
  expect(container.textContent).not.toContain("bank_transfer");
  expect(screen.getByText("Paid · Bank transfer")).toBeVisible();
});
