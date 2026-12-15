import { expect, test } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { PeachGuide } from "./PeachGuide";

const guide = (mode: string, stage: string) => renderToStaticMarkup(<PeachGuide mode={mode} stage={stage} />);
test("World Boss shows both candidates and the shared timing", () => {
  const html = guide("World Boss", "20");
  expect(html).toContain("Defence Up");
  expect(html).toContain("Attack Up");
  expect(html).toContain("8–10.9 s");
  expect(html).toContain("Defence +15% at one stack");
  expect(html).toContain("cannot cleanse");
});
test("stage lookup separates absent, conditional and unknown boss buffs", () => {
  expect(guide("Breakthrough", "39-2")).toContain("No buff-tagged state");
  expect(guide("Chapter Boss", "33")).toContain("branch of");
  expect(guide("Chapter Boss", "33")).toContain("29.8–30.8 s");
  expect(guide("Breakthrough", "26-10")).toContain("Toughness reduces timed player damage");
  expect(guide("Chapter Boss", "17")).toContain("9.7 s");
  expect(guide("Chapter Boss", "51")).toContain("No boss record");
});
