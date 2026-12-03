// Is text readable on the glass? Accessibility scanners give up on transparent backgrounds, so
// this reads the design tokens from index.css and computes the WORST case: every surface over
// the background with either glow at full strength. They start in opposite corners, so the other
// one counts with half of its strength.

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

type Rgb = [number, number, number];
type Rgba = [...Rgb, number];

const css = readFileSync(new URL("./index.css", import.meta.url), "utf8");

function tokens(selector: string): Record<string, Rgba> {
  const start = css.indexOf(`\n${selector} {`);
  const block = css.slice(start, css.indexOf("\n}", start));
  const result: Record<string, Rgba> = {};
  for (const [, name, value] of block.matchAll(/--([\w-]+):\s*([^;]+);/g)) result[name!] = parse(value!);
  return result;
}

function parse(value: string): Rgba {
  if (value.startsWith("#")) {
    const n = (i: number) => parseInt(value.slice(i, i + 2), 16);
    return [n(1), n(3), n(5), 1];
  }
  const [r, g, b, a] = value.match(/[\d.]+/g)!.map(Number);
  return [r!, g!, b!, a ?? 1];
}

const over = ([r, g, b, a]: Rgba, [R, G, B]: Rgb): Rgb => [r * a + R * (1 - a), g * a + G * (1 - a), b * a + B * (1 - a)];

function luminance(color: Rgb): number {
  const [r, g, b] = color.map((v) => {
    const s = v / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

function contrast(a: Rgb, b: Rgb): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe.each([
  ["light", ":root"],
  ["dark", '[data-theme="dark"]'],
])("%s theme", (_, selector) => {
  const t = { ...tokens(":root"), ...tokens(selector) };
  const solid = (name: string) => t[name]!.slice(0, 3) as Rgb;
  const glows = [t["glow-1"]!, t["glow-2"]!];
  const half = ([r, g, b, a]: Rgba): Rgba => [r, g, b, a / 2];
  const pages: Rgb[] = [
    solid("bg"),
    ...glows.map((_g, full) =>
      glows.reduce<Rgb>((c, glow, i) => over(i === full ? glow : half(glow), c), solid("bg")),
    ),
  ];
  const cards = pages.map((p) => over(t.card!, p));
  const tint = (name: string, alpha: number): Rgba => [...solid(name), alpha];
  const surfaces: Record<string, Rgb[]> = {
    card: cards,
    "button or box on a card": cards.map((c) => over(t.raised!, c)),
    "text field on a card": cards.map((c) => over(t.field!, c)),
    "selected row": cards.map((c) => over(tint("accent", 0.1), c)),
    "pressed button": cards.map((c) => over(tint("accent", 0.15), c)),
  };

  for (const [surface, colors] of Object.entries(surfaces)) {
    it.each(["fg", "muted", "accent", "critical", "warning", "info"])(`%s on ${surface}`, (name) => {
      expect(Math.min(...colors.map((c) => contrast(solid(name), c)))).toBeGreaterThanOrEqual(4.5);
    });
  }

  it.each(["critical", "warning", "info"])("%s badge, also on a selected row", (name) => {
    const badge = [...cards, ...surfaces["selected row"]!].map((c) => over(tint(name, 0.08), c));
    expect(Math.min(...badge.map((c) => contrast(solid(name), c)))).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["fg", "muted"])("%s directly on the page", (name) => {
    expect(Math.min(...pages.map((c) => contrast(solid(name), c)))).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["fg", "muted"])("%s in the header while the main button scrolls behind it", (name) => {
    expect(contrast(solid(name), over(t.header!, solid("fill")))).toBeGreaterThanOrEqual(4.5);
  });

  it("text on the main button", () => {
    expect(contrast(solid("fill-fg"), solid("fill"))).toBeGreaterThanOrEqual(4.5);
  });
});
