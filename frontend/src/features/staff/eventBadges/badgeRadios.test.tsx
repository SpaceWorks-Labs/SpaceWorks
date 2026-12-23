import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { SwatchGroup } from "./badgeControls";
import type { BadgeSettings } from "./badgeNormalize";
import { PaperSection } from "./BadgeSections";

// aud-a11y F5: role="radio" promises one Tab stop and arrow keys; these groups gave every option a Tab stop and no keys.
function Swatches() {
  const [value, setValue] = useState<"white" | "ink" | "teal">("white");
  return <SwatchGroup label="Background" value={value} options={["white", "ink", "teal"] as const}
    colourOf={() => null} onChange={setValue} />;
}

const stops = () => screen.getAllByRole("radio").filter(radio => radio.tabIndex === 0);

it("moves the colour choice with the arrow keys from a single Tab stop", () => {
  render(<Swatches />);
  expect(stops()).toHaveLength(1);
  const [first, second] = screen.getAllByRole("radio");
  first.focus();
  fireEvent.keyDown(first, { key: "ArrowRight" });
  expect(second).toHaveFocus();
  expect(second).toHaveAttribute("aria-checked", "true");
  expect(stops()).toEqual([second]);
});

it("keeps one Tab stop in the paper choice and moves it with the arrow keys", () => {
  const onPaper = vi.fn();
  const presets = [{ id: "cr80", width_mm: 86, height_mm: 54 }, { id: "a6", width_mm: 148, height_mm: 105 }];
  render(<PaperSection settings={{ widthMm: 86, heightMm: 54 } as BadgeSettings} presets={presets} onPaper={onPaper} update={vi.fn()} />);
  expect(stops()).toHaveLength(1);
  const [cr80, a6] = screen.getAllByRole("radio");
  expect(cr80).toHaveAttribute("tabindex", "0");
  cr80.focus();
  fireEvent.keyDown(cr80, { key: "ArrowRight" });
  expect(a6).toHaveFocus();
  expect(onPaper).toHaveBeenCalledWith(148, 105);
});
