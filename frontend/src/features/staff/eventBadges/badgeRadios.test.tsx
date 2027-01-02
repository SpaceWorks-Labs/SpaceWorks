import { fireEvent, render, screen, within } from "@testing-library/react";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import { SwatchGroup } from "./badgeControls";
import { defaultSettings, type BadgeSettings } from "./badgeNormalize";
import { ColourSection, PaperSection } from "./BadgeSections";
import { ShowSection } from "./BadgeShowSection";
import { BadgeWatermarkSection } from "./BadgeWatermarkSection";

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

// aud-a11y-r2 F9: the other four groups in the designer, the disabled option skipped.
function Designer({ initial }: { initial: Partial<BadgeSettings> }) {
  const [settings, setSettings] = useState<BadgeSettings>({ ...defaultSettings("Event"), ...initial });
  const update = (patch: Partial<BadgeSettings>) => setSettings(current => ({ ...current, ...patch }));
  return <><ColourSection settings={settings} update={update} />
    <ShowSection settings={settings} update={update} toggleItem={() => undefined} />
    <BadgeWatermarkSection settings={settings} update={update} /></>;
}

it.each([
  ["Colour mode", "Colour", "Black and white"],
  ["Photo shape", "Circle", "Rounded square"],
  ["Watermark", "None", "Text"],
])("gives %s one Tab stop and arrow keys", (group, from, to) => {
  render(<Designer initial={{ colorMode: "colour", showPhoto: true, photoShape: "circle" }} />);
  const radios = within(screen.getByRole("radiogroup", { name: group }));
  const first = radios.getByRole("radio", { name: from });
  expect(radios.getAllByRole("radio").filter(radio => radio.tabIndex === 0)).toEqual([first]);
  first.focus();
  fireEvent.keyDown(first, { key: "ArrowRight" });
  const next = within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", { name: to });
  expect(next).toHaveFocus();
  expect(next).toHaveAttribute("aria-checked", "true");
});

it("skips the unavailable image watermark and moves the watermark colour by arrow keys", () => {
  render(<Designer initial={{ watermark: { ...defaultSettings("Event").watermark, kind: "text" } }} />);
  const text = screen.getByRole("radio", { name: "Text" });
  text.focus();
  fireEvent.keyDown(text, { key: "ArrowRight" });
  const none = screen.getByRole("radio", { name: "None" });
  expect(none).toHaveFocus();
  fireEvent.keyDown(none, { key: "ArrowLeft" });
  expect(screen.getByRole("radio", { name: "Text" })).toHaveFocus();
  const colours = within(screen.getByRole("radiogroup", { name: "Watermark colour" }));
  const accent = colours.getByRole("radio", { name: "Accent colour" });
  accent.focus();
  fireEvent.keyDown(accent, { key: "ArrowRight" });
  expect(colours.getByRole("radio", { name: "Text colour" })).toHaveFocus();
});

it("pairs every role=radio in the app with arrow-key handling", () => {
  const walk = (dir: string): string[] => readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : name.endsWith(".tsx") && !name.includes(".test.") ? [path] : [];
  });
  const missing = walk(join(process.cwd(), "src")).filter(path => {
    const source = readFileSync(path, "utf8");
    return source.includes('role="radio"') && !/\brove\(|useRovingFocus/.test(source);
  });
  expect(missing, "a role=\"radio\" group needs rove() and one tabIndex=0, or use SegmentedControl").toEqual([]);
});
