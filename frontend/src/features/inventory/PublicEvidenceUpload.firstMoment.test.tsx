import { createRoot } from "react-dom/client";
import { act } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { PublicEvidenceUpload } from "./PublicEvidenceUpload";

vi.mock("./selfCheckoutApi", async original => ({
  ...(await original<object>()),
  requestPublicEvidenceUpload: vi.fn(() => new Promise(() => undefined)),
}));

const environment = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean };
afterEach(() => { environment.IS_REACT_ACT_ENVIRONMENT = true; document.body.innerHTML = ""; });

// The field is on the page a moment before React runs its mount effects. act() hides that moment, so it stays off here.
it("keeps showing the upload of a photo chosen in the moment the field appears", async () => {
  environment.IS_REACT_ACT_ENVIRONMENT = false;
  const host = document.body.appendChild(document.createElement("div"));
  const chosen = new Promise<HTMLInputElement>(resolve => {
    const watch = new MutationObserver(() => {
      const input = host.querySelector<HTMLInputElement>("input[type=file]");
      if (!input) return;
      watch.disconnect();
      Object.defineProperty(input, "files", { value: [new File(["x"], "tool.png", { type: "image/png" })] });
      input.dispatchEvent(new Event("change", { bubbles: true }));
      resolve(input);
    });
    watch.observe(host, { childList: true, subtree: true });
  });
  const root = createRoot(host);
  root.render(<PublicEvidenceUpload slug="lab" evidenceType="issue" onUploaded={vi.fn()} />);
  const input = await chosen;
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(input).toBeDisabled();
  expect(host).toHaveTextContent("Uploading tool.png...");
  environment.IS_REACT_ACT_ENVIRONMENT = true;
  act(() => root.unmount());
});
