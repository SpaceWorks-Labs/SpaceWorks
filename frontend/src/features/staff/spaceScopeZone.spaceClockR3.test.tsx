/** space-clock-r3 F4: in a drawer of another space, forms mount only once that space's zone is known, so a value
 *  a form takes at its first render (a default window, an untouched time) is on the space's clock. */
import { render, screen } from "@testing-library/react";
import { useContext, useState } from "react";
import { expect, it, vi } from "vitest";

import { SpaceScope } from "./SpaceScope";
import { StaffListContext } from "./StaffListContext";

const boot = vi.hoisted(() => ({ value: { isLoading: true, data: undefined } as { isLoading: boolean; data?: unknown } }));
vi.mock("../inventory/usePublicInventory", async original => ({ ...(await original<object>()), useTenantBootstrap: () => boot.value }));

function FirstZone() {
  const context = useContext(StaffListContext);
  const [zone] = useState(() => context.makerspace?.timezone ?? "none");
  return <p>{`first zone ${zone}`}</p>;
}

it("waits for the other space's zone before mounting its forms", () => {
  const tree = () => <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 1, timezone: "Europe/Berlin" } }}>
    <SpaceScope makerspaceId={2} slug="far"><FirstZone /></SpaceScope></StaffListContext.Provider>;
  const view = render(tree());
  expect(screen.queryByText(/first zone/)).toBeNull();
  boot.value = { isLoading: false, data: { modules: [], features: [], makerspace: { timezone: "Pacific/Chatham" } } };
  view.rerender(tree());
  expect(screen.getByText("first zone Pacific/Chatham")).toBeVisible();
});
