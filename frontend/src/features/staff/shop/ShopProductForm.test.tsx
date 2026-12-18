import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { ShopProductForm } from "./ShopProductForm";
import { shopAccess } from "./shopAccess";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));

it("keeps product fields in a shrinkable column as variant options are added", async () => {
  vi.mocked(staffRequest).mockResolvedValueOnce({ currency: "usd" });
  const access = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  render(<QueryClientProvider client={new QueryClient()}>
    <ShopProductForm makerspaceId={4} productId={null} access={access} onDone={vi.fn()} />
  </QueryClientProvider>);

  const description = await screen.findByRole("textbox", { name: "Description" });
  fireEvent.click(screen.getByRole("button", { name: "Add an option" }));
  const option = screen.getByRole("textbox", { name: "Option" });
  const column = description.closest(".grid-cols-1");
  expect(column).toHaveClass("[&>*]:min-w-0", "[&_.desk-input]:min-w-0", "[&_.desk-input]:max-w-full");
  expect(column).toContainElement(option);
  fireEvent.change(option, { target: { value: "Finish" } });
  expect(option).toHaveValue("Finish");
});
