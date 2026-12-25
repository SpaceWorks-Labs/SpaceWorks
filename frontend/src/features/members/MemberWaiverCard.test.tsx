import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { MemberWaiverCard } from "./MemberWaiverCard";
import { WaiverLink } from "./WaiverLink";

const at = (path: string, node: React.ReactNode) => <MemoryRouter initialEntries={[path]}>{node}</MemoryRouter>;
const card = <MemberWaiverCard waiver={{ has_waiver: true, version: "2", body: "Wear goggles" }} required onAccept={() => undefined} />;

describe("the way to the waiver (persona-fx-membership-r2 F6)", () => {
  it("moves to the card once it has loaded when the address names it", () => {
    const view = render(at("/member#current-waiver", null));
    view.rerender(at("/member#current-waiver", card));
    expect(screen.getByRole("heading", { name: "Current waiver (2)" })).toHaveFocus();
    screen.getByRole("button", { name: "Accept waiver" }).focus();
    view.rerender(at("/member#current-waiver", card)); // a refresh of the data does not pull the reader back
    expect(screen.getByRole("button", { name: "Accept waiver" })).toHaveFocus();
  });

  it("leaves the focus alone on an ordinary visit", () => {
    render(at("/member", card));
    expect(document.body).toHaveFocus();
  });

  it("links the refusal that asks for the waiver, and no other", () => {
    const refusal = (code: string) => new StructuredApiError(403, { code, detail: "No" });
    const view = render(at("/m/lab", <WaiverLink slug="lab" error={refusal("waiver_acceptance_required")} />));
    expect(screen.getByRole("link", { name: "Read the waiver" })).toHaveAttribute("href", "/m/lab/member#current-waiver");
    view.rerender(at("/m/lab", <WaiverLink slug="lab" error={refusal("presence_required")} />));
    expect(screen.queryByRole("link")).toBeNull();
  });
});
