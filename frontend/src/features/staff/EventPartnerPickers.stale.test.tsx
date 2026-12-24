import { fireEvent, render, screen } from "@testing-library/react";
import { act } from "react";
import { expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  partners: { data: { results: [{ id: 7, name: "Old Lab", slug: "old-lab" }] }, isPlaceholderData: true, isFetching: true, error: null },
}));
vi.mock("./eventPartnersApi", () => ({
  usePartnerMakerspaces: () => state.partners,
  useOrganizationDirectory: () => state.partners,
}));
vi.mock("./organizationsApi", () => ({ useOrganizations: () => state.partners }));

import { PartnerMakerspacePicker } from "./EventPartnerPickers";

it("r2 F1: while a second search is pending, the first search's makerspaces are not offered", async () => {
  const onChange = vi.fn();
  render(<PartnerMakerspacePicker selected={[]} onChange={onChange} hostId={1} />);
  const input = screen.getByRole("combobox", { name: "Partner makerspaces" });
  fireEvent.focus(input);
  fireEvent.change(input, { target: { value: "new" } });
  await act(() => new Promise((resolve) => setTimeout(resolve, 300)));
  expect(screen.queryByRole("option", { name: /Old Lab/ })).not.toBeInTheDocument();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(onChange).not.toHaveBeenCalled();
});
