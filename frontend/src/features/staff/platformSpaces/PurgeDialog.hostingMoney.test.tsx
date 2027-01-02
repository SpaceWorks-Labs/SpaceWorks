import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../lib/api/errors";
import { PurgeDialog } from "./PurgeDialog";
import type { HealthCard } from "./spacesApi";

const mutate = vi.hoisted(() => vi.fn());
const refusal = vi.hoisted(() => ({ value: null as unknown }));
vi.mock("./spacesApi", async importActual => ({
  ...await importActual<typeof import("./spacesApi")>(),
  useSpaceAction: () => ({ mutate, isPending: false, error: refusal.value }),
}));

describe("a purge while the platform owes the space a hosting payment", () => {
  it("goes on only with the ticked box", () => {
    refusal.value = new StructuredApiError(409, { code: "purge_refused_hosting_money", detail: "The platform still owes this space." });
    render(<PurgeDialog card={{ id: 3, name: "North", slug: "north", lifecycle_state: "active" } as HealthCard} onClose={() => {}} />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "north" } });
    const confirm = screen.getByRole("button", { name: "Purge for good" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /settle the extra hosting payment/ }));
    fireEvent.click(confirm);
    expect(mutate).toHaveBeenCalledWith({ confirm_slug: "north", confirm_hosting_money: true });
  });
});
