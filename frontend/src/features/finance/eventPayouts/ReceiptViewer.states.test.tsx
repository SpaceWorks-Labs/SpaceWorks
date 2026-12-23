import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { ReceiptViewer } from "./ReceiptViewer";
import { scope } from "./testData";
import type { Receipt } from "./types";
vi.mock("../../../lib/api", () => ({ staffRequest: vi.fn(), memberRequest: vi.fn(), staffRequestBlob: vi.fn() }));

const reserved: Receipt = { id: 9, generation: 1, bytes: null, sha256: "", state: "initiated", mime: "application/pdf" };

describe("receipt metadata (line-web-02-r5 F4)", () => {
  it("says the size of a reserved upload is not measured yet and names its state", () => {
    render(<ReceiptViewer scope={scope} receipt={reserved} />);
    const line = screen.getByText(/size not measured yet/);
    expect(line).toHaveTextContent("application/pdf · size not measured yet · generation 1 · Upload started");
    expect(line.textContent).not.toMatch(/0 bytes|initiated/);
  });

  it("shows a measured size with the translated state", () => {
    render(<ReceiptViewer scope={scope} receipt={{ ...reserved, bytes: 1200, state: "attached", sha256: "hash" }} />);
    expect(screen.getByText(/bytes ·/).textContent).toMatch(/· Attached$/);
    expect(screen.queryByText(/size not measured yet/)).toBeNull();
  });
});
